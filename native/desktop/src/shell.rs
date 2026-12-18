use crate::{
    asset_protocol, business_api, instance, project_runtime_lifecycle, task_runtime,
    template_runtime, Backend,
};
use beaver_core::{files::Files, store::Store};
use serde_json::{json, Value};
use std::{
    fs,
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Emitter, Manager,
};

#[tauri::command]
fn beaver_window(window: tauri::WebviewWindow, command: String) -> Result<Value, String> {
    let action = match command.as_str() {
        "state" => Ok(()),
        "minimize" => {
            if window.label() == "main" {
                crate::battle::stop();
            }
            window.minimize()
        }
        "startDragging" => window.start_dragging(),
        "toggleMaximize" => window.is_maximized().and_then(|maximized| {
            if maximized {
                window.unmaximize()
            } else {
                window.maximize()
            }
        }),
        "close" if window.label() == "main" => {
            crate::battle::stop();
            window.hide()
        }
        "close" => {
            window.close().map_err(|e| e.to_string())?;
            return Ok(Value::Null);
        }
        _ => return Err("未知窗口操作".into()),
    };
    action.map_err(|e| e.to_string())?;
    Ok(json!({"maximized":window.is_maximized().map_err(|e| e.to_string())?}))
}

pub(crate) fn run() {
    tauri::Builder::default()
        .register_asynchronous_uri_scheme_protocol("beaver-asset", |context, request, responder| {
            let backend = context.app_handle().state::<Arc<Backend>>().inner().clone();
            asset_protocol::serve(
                backend,
                context.webview_label().to_owned(),
                request,
                responder,
            );
        })
        .setup(|app| {
            // Native preview never opens the Electron data root implicitly.
            let root = std::env::var_os("BEAVER_DATA_DIR")
                .map(PathBuf::from)
                .unwrap_or(app.path().app_data_dir()?);
            beaver_core::migration_bundle::ensure_activated(&root)?;
            fs::create_dir_all(&root)?;
            let Some(mut instance) = instance::Instance::acquire(&root)? else {
                std::process::exit(0);
            };
            let handle = app.handle().clone();
            instance.listen(move || {
                let app = handle.clone();
                let _ = handle.run_on_main_thread(move || show_main(&app));
            })?;
            let mut store = Store::open(&root)?;
            project_runtime_lifecycle::recover(&mut store, &Files::new(root.clone()))?;
            let store = Arc::new(Mutex::new(store));
            app.manage(crate::naccount::Account::new(store.clone()));
            let project_storage = Arc::new(
                beaver_core::project_storage_router::ProjectStorageRouter::new(store.clone()),
            );
            project_runtime_lifecycle::open_registered_local(&project_storage)?;
            let scheduler = tauri::async_runtime::block_on(async {
                task_runtime::start(
                    app.handle().clone(),
                    &root,
                    store.clone(),
                    store.clone(),
                    project_storage.clone(),
                )
            })?;
            let validation = crate::validation_runtime::start(
                app.handle().clone(),
                &root,
                store.clone(),
                store.clone(),
                project_storage.clone(),
                scheduler.clone(),
            )?;
            let planning = crate::object_task_planning_runtime::start(
                store.clone(),
                Arc::new({
                    let app = app.handle().clone();
                    move |project_id| {
                        let _ =
                            app.emit("beaver:planning-changed", json!({"projectId": project_id}));
                        let _ = app.emit("beaver:changed", json!({"projectId": project_id}));
                    }
                }),
            );
            let backend = Arc::new(Backend {
                store,
                project_storage,
                scheduler,
                validation,
                planning,
                titles: beaver_core::object_task_title_service::Service::default(),
                players: beaver_core::game_play::Players::default(),
                root,
                closing: AtomicBool::new(false),
                api_calls: Arc::new(tokio::sync::Semaphore::new(
                    business_api::MAX_CALLS as usize,
                )),
                operations: Mutex::new(()),
                setup: beaver_core::tool_setup::Setup::default(),
                setup_gate: Mutex::new(()),
                template_gate: Mutex::new(()),
                template_cancel: Mutex::new(None),
                captures: Mutex::new(beaver_core::capture::Capture::default()),
                _instance: instance,
            });
            business_api::start(app.handle().clone(), backend.clone())?;
            app.manage(backend);
            let show = MenuItem::with_id(app, "show", "打开 Beaver", true, None::<&str>)?;
            let exit = MenuItem::with_id(app, "exit", "退出", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show, &exit])?;
            let icon = app.default_window_icon().ok_or("missing app icon")?.clone();
            TrayIconBuilder::new()
                .icon(icon)
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => {
                        show_main(app);
                    }
                    "exit" => {
                        crate::battle::stop();
                        let backend = app.state::<Arc<Backend>>().inner().clone();
                        if !backend.closing.swap(true, Ordering::SeqCst) {
                            let app = app.clone();
                            tauri::async_runtime::spawn(async move {
                                let _ = backend.setup.cancel();
                                let _ = template_runtime::cancel(&backend);
                                if let Err(error) = backend.titles.shutdown().await {
                                    let _ = app.emit("beaver:shutdown-error", error);
                                }
                                if let Err(error) = backend.players.shutdown().await {
                                    let _ = app.emit("beaver:shutdown-error", error.to_string());
                                }
                                if let Err(error) = backend.scheduler.shutdown().await {
                                    let _ = app.emit("beaver:shutdown-error", error);
                                }
                                if let Err(error) = backend.planning.shutdown().await {
                                    let _ = app.emit("beaver:shutdown-error", error.to_string());
                                }
                                if let Err(error) =
                                    beaver_core::framework::shutdown(&backend.store).await
                                {
                                    let _ = app.emit("beaver:shutdown-error", error.to_string());
                                }
                                let project_runtimes = match backend.project_storage.runtimes() {
                                    Ok(runtimes) => runtimes,
                                    Err(error) => {
                                        let _ =
                                            app.emit("beaver:shutdown-error", error.to_string());
                                        Vec::new()
                                    }
                                };
                                for runtime in &project_runtimes {
                                    if let Err(error) =
                                        beaver_core::framework::shutdown(&runtime.store()).await
                                    {
                                        let _ =
                                            app.emit("beaver:shutdown-error", error.to_string());
                                    }
                                }
                                drop(project_runtimes);
                                let _api_calls = backend
                                    .api_calls
                                    .clone()
                                    .acquire_many_owned(business_api::MAX_CALLS)
                                    .await;
                                tauri::async_runtime::spawn_blocking(move || {
                                    if let Err(error) = backend.validation.shutdown() {
                                        let _ =
                                            app.emit("beaver:shutdown-error", error.to_string());
                                    }
                                    let _setup = backend.setup_gate.lock();
                                    let _templates = backend.template_gate.lock();
                                    let _captures = backend.captures.lock();
                                    let _operations = backend.operations.lock();
                                    if let Err(error) = backend.project_storage.close_all() {
                                        let _ =
                                            app.emit("beaver:shutdown-error", error.to_string());
                                    }
                                    let _guard = backend.store.lock();
                                    app.exit(0);
                                })
                                .await
                                .ok();
                            });
                        }
                    }
                    _ => {}
                })
                .build(app)?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            crate::beaver_call,
            crate::after_rain::beaver_after_rain,
            crate::battle::beaver_battle,
            crate::music_preview::beaver_music_example,
            crate::music_preview::beaver_music_check,
            crate::music_preview::beaver_music_edit,
            crate::music_preview::beaver_music_rescore,
            crate::music_preview::beaver_music_render,
            crate::music_preview::beaver_music_event,
            crate::music_session::beaver_music_session,
            beaver_window,
            crate::naccount::beaver_account
        ])
        .on_window_event(|window, event| match event {
            tauri::WindowEvent::CloseRequested { api, .. } if window.label() == "main" => {
                api.prevent_close();
                crate::battle::stop();
                let _ = window.hide();
            }
            tauri::WindowEvent::Destroyed => {
                if window.label() == "main" {
                    crate::battle::stop();
                }
                crate::asset_task_windows::release(window.app_handle(), window.label());
            }
            tauri::WindowEvent::Resized(_) => {
                if window.label() == "main" && window.is_minimized().unwrap_or(false) {
                    crate::battle::stop();
                }
                let _ = window.emit(
                    "beaver:window-state",
                    json!({"maximized":window.is_maximized().unwrap_or(false)}),
                );
            }
            _ => {}
        })
        .run(tauri::generate_context!())
        .expect("Beaver native runtime failed");
}

fn show_main(app: &tauri::AppHandle) {
    if app
        .try_state::<Arc<Backend>>()
        .is_some_and(|backend| backend.closing.load(Ordering::SeqCst))
    {
        return;
    }
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        if window.is_minimized().unwrap_or(false) {
            let _ = window.unminimize();
        }
        let _ = window.set_focus();
    }
}
