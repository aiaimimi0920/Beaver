use super::{list_files, safe_path, walk_files};
use anyhow::Result;
use std::{fs, io, path::Path};

#[test]
fn snapshot_walk_checks_one_fresh_leaf_per_listed_entry() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    fs::create_dir(root.join("models"))?;
    fs::create_dir(root.join("models").join("parts"))?;
    fs::write(root.join("models").join("parts").join("mesh.bin"), "mesh")?;
    fs::write(root.join("project.godot"), "project")?;
    fs::create_dir(root.join(".godot"))?;
    fs::write(root.join(".godot").join("cache"), "ignored")?;

    let mut queries = 0;
    let paths = walk_files(root, |path| {
        queries += 1;
        fs::symlink_metadata(path)
    })?;
    assert_eq!(paths, ["models/parts/mesh.bin", "project.godot"]);
    // Classification: depths 1 + 2 + 3 + 1. Directory entry rechecks: 1 + 2.
    // Old traversal also queried the same leaf again for all four entries.
    assert_eq!(queries, 10);
    Ok(())
}

#[test]
fn snapshot_walk_refuses_missing_leaf_but_write_path_may_be_new() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let absent = fs::canonicalize(root)?.join("new").join("asset.bin");
    assert_eq!(safe_path(root, "new/asset.bin")?, absent);
    assert!(safe_path(root, "new/../asset.bin").is_err());

    fs::write(root.join("vanished.bin"), "visible in read_dir")?;
    let error = walk_files(root, |path| {
        if path.file_name().and_then(|name| name.to_str()) == Some("vanished.bin") {
            return Err(io::Error::new(io::ErrorKind::NotFound, "fixture vanished"));
        }
        fs::symlink_metadata(path)
    })
    .unwrap_err();
    assert_eq!(
        error.downcast_ref::<io::Error>().unwrap().kind(),
        io::ErrorKind::NotFound
    );
    Ok(())
}

#[cfg(any(windows, unix))]
fn link_directory(path: &Path, target: &Path) -> io::Result<()> {
    #[cfg(windows)]
    {
        let output = std::process::Command::new("cmd.exe")
            .args(["/D", "/C", "mklink", "/J"])
            .arg(path)
            .arg(target)
            .output()?;
        if !output.status.success() {
            return Err(io::Error::other(format!(
                "fixture junction failed: {output:?}"
            )));
        }
        Ok(())
    }
    #[cfg(unix)]
    std::os::unix::fs::symlink(target, path)
}

#[cfg(any(windows, unix))]
fn unlink_directory(path: &Path) -> io::Result<()> {
    #[cfg(windows)]
    return fs::remove_dir(path);
    #[cfg(unix)]
    fs::remove_file(path)
}

#[cfg(any(windows, unix))]
#[test]
fn snapshot_walk_rejects_reparse_leaves_and_reparse_ancestors() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("project");
    let target = temp.path().join("other-tree");
    fs::create_dir(&root)?;
    fs::create_dir(&target)?;
    fs::write(target.join("mesh.bin"), "fixture")?;
    let path = root.join("alias");
    link_directory(&path, &target)?;
    let listing = list_files(&root);
    let nested = safe_path(&root, "alias/mesh.bin");
    unlink_directory(&path)?;
    assert!(listing.is_err());
    assert!(nested.is_err());
    assert_eq!(fs::read_to_string(target.join("mesh.bin"))?, "fixture");
    Ok(())
}

#[cfg(any(windows, unix))]
#[test]
fn snapshot_walk_rechecks_a_directory_before_descending() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let target = temp.path().join("other-tree");
    let root = temp.path().join("project");
    let directory = root.join("dir");
    fs::create_dir(&target)?;
    fs::create_dir(&root)?;
    fs::create_dir(&directory)?;
    fs::write(target.join("mesh.bin"), "fixture")?;
    let checked = fs::canonicalize(&root)?.join("dir");
    let mut probes = 0;
    let result = walk_files(&root, |path| {
        if path == checked {
            probes += 1;
            if probes == 2 {
                fs::remove_dir(&directory)?;
                link_directory(&directory, &target)?;
            }
        }
        fs::symlink_metadata(path)
    });
    if probes >= 2 && fs::symlink_metadata(&directory).is_ok_and(|value| super::linked(&value)) {
        unlink_directory(&directory)?;
    }
    assert_eq!(probes, 2);
    assert!(result
        .unwrap_err()
        .to_string()
        .contains("符号链接或目录联接"));
    assert_eq!(fs::read_to_string(target.join("mesh.bin"))?, "fixture");
    Ok(())
}
