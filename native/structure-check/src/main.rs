//! Compile the exact Core scanner without linking the application or its embedded UI.
#[path = "../../core/src/code_structure/engine.rs"]
pub mod engine;
// Reuse reparse-point checks. Asset and snapshot callers live in Core.
#[allow(dead_code)]
#[path = "../../core/src/files_paths.rs"]
mod files;

fn main() {
    match engine::cli::run(std::env::args_os().skip(1).collect()) {
        Ok(true) => {}
        Ok(false) => std::process::exit(1),
        Err(error) => {
            eprintln!("Code structure: {error}");
            std::process::exit(2);
        }
    }
}
