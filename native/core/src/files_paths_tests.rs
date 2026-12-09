use super::{checked_asset_metadata, list_files, safe_path, walk_files};
use anyhow::Result;
use serde_json::json;
use std::{
    fs, io,
    path::Path,
    time::{Duration, UNIX_EPOCH},
};

#[test]
fn asset_listing_preserves_order_kind_length_and_fresh_mtime() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    for dir in ["assets", ".godot", "exports"] {
        fs::create_dir(root.join(dir))?;
    }
    let stamp = UNIX_EPOCH + Duration::from_secs(1_700_000_000);
    let put = |relative, contents: &str, time| -> io::Result<()> {
        let path = root.join(relative);
        fs::write(&path, contents)?;
        fs::File::options()
            .write(true)
            .open(path)?
            .set_modified(time)
    };
    for (relative, contents) in [
        ("readme.md", "notes"),
        ("assets/track.MP3", "music"),
        ("assets/face.GLB", "mesh"),
        ("asset.bin", "data"),
        (".godot/cache", "not an asset"),
        ("exports/result.png", "also excluded"),
    ] {
        put(relative, contents, stamp)?;
    }
    assert_eq!(
        list_files(root)?,
        [
            "asset.bin",
            "assets/face.GLB",
            "assets/track.MP3",
            "readme.md"
        ]
    );
    let changed = stamp + Duration::from_secs(120);
    put("assets/track.MP3", "longer music", changed)?;
    let fresh = checked_asset_metadata(root, "assets/track.MP3")?;
    assert_eq!((fresh.len(), fresh.modified()?), (12, changed));
    assert_eq!(
        crate::documents::assets(root)?,
        [
            json!({"path":"asset.bin","bytes":4,"kind":"other","modifiedAt":"2023-11-14T22:13:20.000Z"}),
            json!({"path":"assets/face.GLB","bytes":4,"kind":"model","modifiedAt":"2023-11-14T22:13:20.000Z"}),
            json!({"path":"assets/track.MP3","bytes":12,"kind":"audio","modifiedAt":"2023-11-14T22:15:20.000Z"}),
            json!({"path":"readme.md","bytes":5,"kind":"text","modifiedAt":"2023-11-14T22:13:20.000Z"}),
        ]
    );
    Ok(())
}

#[test]
fn asset_metadata_keeps_missing_root_leaf_and_invalid_path_errors() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let absent_root = root.join("missing");
    for (base, relative) in [
        (root, "gone"),
        (root, "missing/gone"),
        (absent_root.as_path(), "leaf"),
    ] {
        let before = safe_path(base, relative).and_then(|path| Ok(fs::metadata(path)?));
        let old = before.unwrap_err();
        let new = checked_asset_metadata(base, relative).unwrap_err();
        let old = old.downcast_ref::<io::Error>().unwrap();
        let new = new.downcast_ref::<io::Error>().unwrap();
        assert_eq!(new.kind(), io::ErrorKind::NotFound);
        assert_eq!(new.raw_os_error(), old.raw_os_error());
    }
    for relative in ["", "a/../b", "/leaf", "C:/leaf", "a//b", "a\\b"] {
        let old = safe_path(root, relative).unwrap_err();
        let new = checked_asset_metadata(root, relative).unwrap_err();
        assert_eq!(new.to_string(), old.to_string());
    }
    Ok(())
}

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
    let asset_list = crate::documents::assets(&root);
    let asset_leaf = checked_asset_metadata(&root, "alias");
    let asset_nested = checked_asset_metadata(&root, "alias/mesh.bin");
    unlink_directory(&path)?;
    let refused = listing.unwrap_err().to_string();
    assert!(refused.contains("符号链接或目录联接"));
    for error in [
        nested.unwrap_err(),
        asset_list.unwrap_err(),
        asset_leaf.unwrap_err(),
        asset_nested.unwrap_err(),
    ] {
        assert_eq!(error.to_string(), refused);
    }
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
