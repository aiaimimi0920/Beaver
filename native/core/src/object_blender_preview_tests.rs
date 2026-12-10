use super::*;
#[path = "object_blender_live_tests.rs"]
mod live;
use crate::{
    object_catalog::ObjectFile,
    object_catalog_test_fixture::{capture_request, Fixture},
    object_registration, object_version_capture,
    validation::{
        self,
        model::Run,
        service::{Service, Tools},
    },
};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::Path,
    sync::{atomic::AtomicBool, Arc},
    time::{Duration, Instant},
};

fn capture(engine: &str, mode: &str) -> Result<(Fixture, Target)> {
    let f = Fixture::new()?;
    let source = f.temp.path().join("scene.blend");
    const UDIM_TILES: [&str; 2] = ["Textures/Fabric.1001.png", "Textures/Fabric.1002.png"];
    let udim = matches!(mode, "udim-complete" | "udim-unselected");
    if udim {
        fs::create_dir(f.temp.path().join("Textures"))?;
        for (tile, color) in UDIM_TILES
            .into_iter()
            .zip([[201, 19, 37, 255], [9, 70, 214, 255]])
        {
            image::RgbaImage::from_pixel(16, 16, image::Rgba(color))
                .save(f.temp.path().join(tile))?;
        }
    }
    let script = f.temp.path().join("fixture.py");
    fs::write(
        &script,
        r#"import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
material = bpy.data.materials.new("Green")
material.diffuse_color = (0.02, 0.8, 0.04, 1)
bpy.context.object.data.materials.append(material)
mode, destination = sys.argv[-2:]
if mode in {"direct-hidden-far", "only-hidden-direct", "only-excluded-direct"}:
    scene = bpy.context.scene
    parent = bpy.data.collections.new("Excluded from final preview")
    scene.collection.children.link(parent)
    nested = bpy.data.collections.new("Nested direct mesh")
    parent.children.link(nested)
    if mode == "direct-hidden-far":
        bpy.ops.mesh.primitive_cube_add(location=(8000, 0, 0))
    mesh = bpy.context.object
    for owner in list(mesh.users_collection):
        owner.objects.unlink(mesh)
    nested.objects.link(mesh)
    if mode == "only-excluded-direct":
        bpy.context.view_layer.layer_collection.children[parent.name].exclude = True
    else:
        parent.hide_render = True
if mode in {"collection-instance", "hidden-instance-layer"}:
    mesh = bpy.context.object
    collection = bpy.data.collections.new("Instance source collection")
    for parent in list(mesh.users_collection):
        parent.objects.unlink(mesh)
    collection.objects.link(mesh)
    collection.instance_offset = (1.1, -0.5, 0.2)
    mesh.location = (2, 0.35, -0.8)
    instance = bpy.data.objects.new("Only Instance", None)
    owner = bpy.context.scene.collection
    if mode == "hidden-instance-layer":
        owner = bpy.data.collections.new("Excluded owner")
        bpy.context.scene.collection.children.link(owner)
        bpy.context.view_layer.layer_collection.children[owner.name].exclude = True
    owner.objects.link(instance)
    instance.instance_type = "COLLECTION"
    instance.instance_collection = collection
    instance.location = (24, -11, 5)
    instance.rotation_euler = (0.2, -0.3, 0.6)
    instance.scale = (1.25, 0.7, 1.9)
if mode in {"plain-font", "only-hidden-font", "only-extruded-font", "font-with-excluded-mesh"}:
    from math import pi
    bpy.data.objects.remove(bpy.context.object, do_unlink=True)
    scene = bpy.context.scene
    parent = bpy.data.objects.new("Sign World Parent", None)
    scene.collection.objects.link(parent)
    parent.location = (57, -39, 12)
    parent.scale = (1.15, 1.3, .8)
    parent.rotation_euler.z = .32
    def label(name, owner, location):
        data = bpy.data.curves.new(name, "FONT")
        data.body = "EXIT"
        data.align_x = "CENTER"
        data.align_y = "CENTER"
        data.materials.append(material)
        text = bpy.data.objects.new(name, data)
        owner.objects.link(text)
        text.location = location
        text.rotation_euler.x = pi / 2
        return text
    sign = label("Renderable Sign", scene.collection, (1, .05, .4))
    sign.parent = parent
    sign.hide_render = mode == "only-hidden-font"
    sign.data.extrude = 0.1 if mode == "only-extruded-font" else 0
    excluded = bpy.data.collections.new("Not Part of the Rendered Layer")
    scene.collection.children.link(excluded)
    label("Distant Excluded Text", excluded, (10000, 30000, 0))
    if mode == "font-with-excluded-mesh":
        bpy.ops.mesh.primitive_cube_add(location=(12000, 27000, 1))
        cube = bpy.context.object
        for owner in list(cube.users_collection):
            owner.objects.unlink(cube)
        excluded.objects.link(cube)
    bpy.context.view_layer.layer_collection.children[excluded.name].exclude = True
if mode == "non-square-automatic":
    scene = bpy.context.scene
    scene.render.pixel_aspect_x = 1.65
    scene.render.pixel_aspect_y = 1.0
    bpy.context.object.scale = (.325, .325, 2.8)
    for name, height, tint in [("Top red", 2.8, (.82,.03,.04,1)),
                               ("Bottom blue", -2.8, (.03,.08,.92,1))]:
        bpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,height))
        bpy.context.object.scale = (1.2,.9,.5)
        marker = bpy.data.materials.new(name)
        marker.diffuse_color = tint
        bpy.context.object.data.materials.append(marker)
if mode in {"render-only-array", "render-viewport-array"}:
    scene = bpy.context.scene
    obj = bpy.context.object
    parent = bpy.data.objects.new("Parent transform", None)
    scene.collection.objects.link(parent)
    parent.location = (6.4, -4.8, .2)
    parent.rotation_euler = (.17, -.25, .32)
    parent.scale = (1.4, .85, .62)
    obj.parent = parent
    obj.scale = (.8, 1.6, 1.05)
    obj.rotation_euler = (.15, .3, -.1)
    modifier = obj.modifiers.new("Render the seven cargo modules", "ARRAY")
    modifier.count = 7
    modifier.relative_offset_displace = (-1.5, .15, .33)
    modifier.show_viewport = mode == "render-viewport-array"
if mode in {"udim-complete", "udim-unselected"}:
    from pathlib import Path
    mesh = bpy.context.object
    tile = Path(destination).parent/"Textures"/"Fabric.1001.png"
    image = bpy.data.images.load(str(tile), check_existing=False)
    image.source = "TILED"
    image.filepath = "//Textures/Fabric.<UDIM>.png"
    if 1002 not in [tile.number for tile in image.tiles]:
        image.tiles.new(1002)
    material.use_nodes = True
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    shader = material.node_tree.nodes.get("Principled BSDF")
    material.node_tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
if mode in {"camera", "picking"}:
    bpy.ops.object.camera_add(location=(0, 0, 8))
    bpy.context.scene.camera = bpy.context.object
if mode == "picking":
    for name, location in [("Occluded", (0, 0, -3)), ("Outside", (100, 0, 0)),
                           ("BehindCamera", (0, 0, 12)), ("BeyondFar", (0, 0, -2000))]:
        bpy.ops.mesh.primitive_cube_add(location=location)
        bpy.context.object.name = name
    bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
    bpy.context.object.name = "UnsupportedModifier"
    bpy.context.object.modifiers.new("Bevel", "BEVEL")
    for i in range(34):
        bpy.ops.mesh.primitive_cube_add(size=0.1, location=(1.5, 0, -i * 0.02))
        bpy.context.object.name = "Extra" + str(i)
if mode == "external":
    image = bpy.data.images.new("Unfrozen", 1, 1)
    image.filepath = "//missing.png"
    image.source = 'FILE'
    image.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=destination)
"#,
    )?;
    let result = crate::process::run_cancellable(
        Path::new(engine),
        &[
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            script.to_str().unwrap(),
            "--",
            mode,
            source.to_str().unwrap(),
        ],
        None,
        Duration::from_secs(60),
        &AtomicBool::new(false),
    )?;
    ensure!(result.code == 0, "{}", result.text);
    let mut registration = f.request("register-blend");
    registration.files = vec![ObjectFile {
        path: "scene.blend".into(),
        role: "source".into(),
    }];
    if udim {
        let selected = if mode == "udim-complete" { 2 } else { 1 };
        for tile in &UDIM_TILES[..selected] {
            registration.files.push(ObjectFile {
                path: (*tile).into(),
                role: "resource".into(),
            });
        }
    }
    let object = object_registration::register(&f.runtime, &registration)?.object;
    let object =
        object_version_capture::capture(&f.runtime, &capture_request(&object, "freeze-blend"))?
            .object;
    let version = &object.versions[0];
    let frozen = version.manifest["files"]
        .as_array()
        .context("Frozen fixture files are missing")?;
    if udim {
        assert!(f.temp.path().join(UDIM_TILES[1]).is_file());
        assert!(frozen.iter().any(|file| file["path"] == UDIM_TILES[0]));
        assert_eq!(
            frozen.iter().any(|file| file["path"] == UDIM_TILES[1]),
            mode == "udim-complete"
        );
    }
    let target = Target {
        project_id: object.project_id.clone(),
        object_id: object.id.clone(),
        version_id: version.version_id.clone(),
        path: "scene.blend".into(),
        sha256: frozen
            .iter()
            .find(|file| file["path"] == "scene.blend")
            .and_then(|file| file["sha256"].as_str())
            .context("Frozen source scene digest missing")?
            .into(),
    };
    fs::remove_file(source)?;
    Ok((f, target))
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER and a graphical Blender render device"]
fn object_blender_preview_real_frozen_render_and_dependency_rejection() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_BLENDER").context("Set BEAVER_TEST_BLENDER")?;
    let mut ordinary_direct = None;
    let mut render_array_control = None;
    for mode in [
        "camera",
        "automatic",
        "non-square-automatic",
        "render-viewport-array",
        "render-only-array",
        "direct-hidden-far",
        "only-hidden-direct",
        "only-excluded-direct",
        "collection-instance",
        "hidden-instance-layer",
        "plain-font",
        "only-hidden-font",
        "only-extruded-font",
        "font-with-excluded-mesh",
        "udim-complete",
        "udim-unselected",
        "external",
    ] {
        let (f, target) = capture(&engine, mode)?;
        let input = json!({"projectId":target.project_id,"target":target,"requestId":"render","resolution":"720p"});
        let receipt = enqueue(&f.runtime, &input)?;
        assert_eq!(receipt, enqueue(&f.runtime, &input)?);
        let executable = engine.clone();
        let service = Service::start(
            f.runtime.store(),
            f.runtime.files(),
            Arc::new(move |context| {
                ensure!(context.engine == "blender", "Wrong engine selected");
                Ok(Tools {
                    engine: executable.clone().into(),
                    ffmpeg: None,
                })
            }),
            Arc::new(|| {}),
        )?;
        let start = Instant::now();
        let result = loop {
            let result = latest(&f.runtime, &target)?;
            if !["queued", "running"].contains(&result["run"]["status"].as_str().unwrap()) {
                break result;
            }
            ensure!(
                start.elapsed() < Duration::from_secs(240),
                "Preview timeout"
            );
            std::thread::sleep(Duration::from_millis(200));
        };
        service.shutdown()?;
        assert_eq!(result, latest(&f.runtime, &target)?);
        assert_eq!(result["projectConfig"], "blender-frozen-v1");
        if matches!(
            mode,
            "external"
                | "hidden-instance-layer"
                | "only-hidden-direct"
                | "only-excluded-direct"
                | "only-hidden-font"
                | "only-extruded-font"
                | "font-with-excluded-mesh"
                | "udim-unselected"
        ) {
            let expected = if matches!(mode, "external" | "udim-unselected") {
                "BLENDER_PREVIEW_DEPENDENCY_NOT_FROZEN"
            } else {
                "BLENDER_PREVIEW_NO_CAMERA_OR_MESH"
            };
            assert_eq!(result["run"]["status"], "failed", "{result}");
            assert!(
                result["run"]["error"].as_str().unwrap().contains(expected),
                "{result}"
            );
            assert!(result["run"]["evidence"].as_array().unwrap().is_empty());
            continue;
        }
        assert_eq!(result["run"]["status"], "completed", "{result}");
        assert!(result["integrityError"].is_null(), "{result}");
        let run: Run = repository::get(
            &f.runtime.store().lock().unwrap(),
            "validationRun",
            receipt["runId"].as_str().unwrap(),
        )?;
        let path = validation::evidence::media_path(&f.runtime.files(), &run, &run.evidence[0].id)?;
        let image = image::open(&path)?.to_rgb8();
        assert_eq!(image.dimensions(), (1280, 720));
        let green = image
            .pixels()
            .filter(|p| {
                u16::from(p[1]) > u16::from(p[0]) + 30 && u16::from(p[1]) > u16::from(p[2]) + 30
            })
            .count();
        assert!(
            green > 1000,
            "Expected visible frozen green geometry: {green}"
        );
        if mode == "non-square-automatic" {
            for channel in [0, 2] {
                let marked = image
                    .pixels()
                    .filter(|pixel| {
                        (0..3).all(|other| {
                            other == channel
                                || u16::from(pixel[channel]) > u16::from(pixel[other]) + 30
                        })
                    })
                    .count();
                assert!(
                    marked > 1000,
                    "Missing end marker in channel {channel}: {marked}"
                );
            }
        }
        if matches!(mode, "render-viewport-array" | "render-only-array") {
            // Only the viewport switch differs. The rendered arrangement is identical.
            let observation = (
                Sha256::digest(image.as_raw()),
                run.evidence[0].state["cameraMatrix"].clone(),
            );
            if let Some(reference) = &render_array_control {
                assert_eq!(&observation, reference);
            } else {
                render_array_control = Some(observation);
            }
        }
        if matches!(mode, "automatic" | "direct-hidden-far") {
            // Ignore Blender's render-time PNG text: the published pixels and
            // automatic framing must match the same scene without the outlier.
            let observation = (
                Sha256::digest(image.as_raw()),
                run.evidence[0].state["cameraMatrix"].clone(),
            );
            if let Some(reference) = &ordinary_direct {
                assert_eq!(&observation, reference);
            } else {
                ordinary_direct = Some(observation);
            }
        }
        if matches!(
            mode,
            "automatic"
                | "collection-instance"
                | "direct-hidden-far"
                | "plain-font"
                | "non-square-automatic"
                | "render-viewport-array"
                | "render-only-array"
        ) {
            for (x, y, pixel) in image.enumerate_pixels() {
                if x < 10 || y < 10 || x >= image.width() - 10 || y >= image.height() - 10 {
                    assert!(
                        pixel.0.iter().all(|channel| *channel < 20),
                        "Automatic camera cropped geometry at {x},{y}"
                    );
                }
            }
        }
        assert_eq!(
            run.evidence[0].state["cameraSource"],
            if mode == "camera" {
                "frozen"
            } else {
                "automatic-bounds-v1"
            }
        );
        if let Ok(output) = std::env::var("BEAVER_PREVIEW_PROOF") {
            fs::create_dir_all(&output)?;
            fs::copy(
                &path,
                Path::new(&output).join(format!("blender-{mode}.png")),
            )?;
            fs::write(
                Path::new(&output).join(format!("blender-{mode}.json")),
                serde_json::to_vec_pretty(&result)?,
            )?;
        }
        fs::write(path, b"corrupted")?;
        assert!(latest(&f.runtime, &target)?["integrityError"].is_string());
    }
    Ok(())
}
