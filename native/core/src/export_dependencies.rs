use crate::files::safe_path;
use anyhow::{bail, ensure, Context, Result};
use object::{
    endian::LittleEndian,
    pe::{ImageDelayloadDescriptor, IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT},
    read::{
        pe::{ImageNtHeaders, PeFile},
        ReadCache, ReadRef,
    },
    Object,
};
use std::{collections::BTreeSet, fs, path::Path};

const MAX_LIBRARIES: usize = 512;
const MAX_NAME_WITH_NUL: u32 = 256;

fn imports(path: &Path) -> Result<(object::Architecture, Vec<String>)> {
    // Read only PE headers/sections, not the potentially large embedded game pack.
    let cache = ReadCache::new(fs::File::open(path)?);
    let file = object::File::parse(&cache)?;
    let architecture = file.architecture();
    let names = match file {
        object::File::Pe32(file) => import_names(&file)?,
        object::File::Pe64(file) => import_names(&file)?,
        _ => bail!("Windows export dependency is not a PE file"),
    };
    Ok((architecture, names.into_iter().collect()))
}

fn add_import(names: &mut BTreeSet<String>, name: &[u8]) -> Result<()> {
    let name = std::str::from_utf8(name)?;
    ensure!(
        !name.is_empty()
            && name
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || b"_.-".contains(&byte)),
        "Invalid native dependency name"
    );
    let normalized = name.to_ascii_lowercase();
    ensure!(
        normalized.ends_with(".dll"),
        "Invalid native dependency name"
    );
    names.insert(normalized);
    ensure!(names.len() <= MAX_LIBRARIES, "Too many native dependencies");
    Ok(())
}

fn import_names<'data, Pe: ImageNtHeaders, R: ReadRef<'data>>(
    file: &PeFile<'data, Pe, R>,
) -> Result<BTreeSet<String>> {
    let mut names = BTreeSet::new();
    if let Some(table) = file.import_table()? {
        let mut descriptors = table.descriptors()?;
        while let Some(descriptor) = descriptors.next()? {
            add_import(&mut names, table.name(descriptor.name.get(LittleEndian))?)?;
        }
    }
    add_delay_imports(file, &mut names)?;
    Ok(names)
}

fn add_delay_imports<'data, Pe: ImageNtHeaders, R: ReadRef<'data>>(
    file: &PeFile<'data, Pe, R>,
    names: &mut BTreeSet<String>,
) -> Result<()> {
    let Some(directory) = file.data_directory(IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT) else {
        return Ok(());
    };
    let row = std::mem::size_of::<ImageDelayloadDescriptor>();
    let size = directory.size.get(LittleEndian) as usize;
    let count = size / row;
    // Include the required terminal null descriptor in the limit.
    ensure!(
        size.is_multiple_of(row) && (1..=MAX_LIBRARIES + 1).contains(&count),
        "Invalid delay-load directory size"
    );
    let sections = file.section_table();
    let (offset, available) = sections
        .pe_file_range_at(directory.virtual_address.get(LittleEndian))
        .context("Invalid delay-load directory range")?;
    ensure!(
        available as usize >= size,
        "Invalid delay-load directory range"
    );
    let data = file.data();
    let table = data
        .read_bytes_at(u64::from(offset), size as u64)
        .map_err(|_| anyhow::anyhow!("Incomplete delay-load directory"))?;
    let (descriptors, _) = object::pod::slice_from_bytes::<ImageDelayloadDescriptor>(table, count)
        .map_err(|_| anyhow::anyhow!("Invalid delay-load descriptors"))?;
    for descriptor in descriptors {
        if descriptor.is_null() {
            return Ok(());
        }
        match descriptor.attributes.get(LittleEndian) {
            // Older pointer-based records were never collected; don't guess their addresses.
            0 => continue,
            // Microsoft delayimp.h: modern descriptors use 32-bit relative addresses.
            1 => {}
            _ => bail!("Unknown delay-load descriptor format"),
        }
        // A valid library name need not be in the section holding the table.
        let (offset, available) = sections
            .pe_file_range_at(descriptor.dll_name_rva.get(LittleEndian))
            .context("Invalid delay-loaded native dependency name")?;
        let start = u64::from(offset);
        let end = start + u64::from(available.min(MAX_NAME_WITH_NUL));
        let name = data
            .read_bytes_at_until(start..end, 0)
            .map_err(|_| anyhow::anyhow!("Invalid delay-loaded native dependency name"))?;
        add_import(names, name)?;
    }
    bail!("Missing delay-load directory terminator")
}

fn lookup(root: &Path, name: &str) -> Result<Option<std::path::PathBuf>> {
    let mut found = None;
    for entry in fs::read_dir(root)? {
        let entry = entry?;
        let filename = entry.file_name();
        let Some(filename) = filename.to_str() else {
            continue;
        };
        if filename.eq_ignore_ascii_case(name) {
            if found.is_some() {
                bail!("Ambiguous native dependency: {name}");
            }
            let path = safe_path(root, filename)?;
            if !path.is_file() {
                bail!("Native dependency is not a regular file: {name}");
            }
            found = Some(path);
        }
    }
    Ok(found)
}

/// Supplement only explicitly selected custom-template libraries. Never search PATH
/// or system directories. Unresolved imports are left to the Windows loader.
pub fn collect(folder: &Path, entry: &str, template_directory: &Path) -> Result<()> {
    let mut pending = vec![safe_path(folder, entry)?];
    let target_architecture = imports(&pending[0])?.0;
    let mut visited = BTreeSet::new();
    while let Some(binary) = pending.pop() {
        let (architecture, names) =
            imports(&binary).with_context(|| format!("Read imports: {}", binary.display()))?;
        if architecture != target_architecture {
            bail!(
                "Native dependency architecture mismatch: {}",
                binary.display()
            );
        }
        for name in names {
            if !visited.insert(name.clone()) {
                continue;
            }
            if visited.len() > MAX_LIBRARIES {
                bail!("Too many transitive native dependencies");
            }
            if let Some(existing) = lookup(folder, &name)? {
                pending.push(existing);
                continue;
            }
            if let Some(source) = lookup(template_directory, &name)? {
                let destination = safe_path(folder, &name)?;
                let mut input = fs::File::open(source)?;
                let mut output = fs::OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open(&destination)?;
                std::io::copy(&mut input, &mut output)?;
                output.sync_all()?;
                pending.push(destination);
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    pub(super) fn pe(name: &str) -> Vec<u8> {
        let mut bytes = vec![0; 1024];
        bytes[..2].copy_from_slice(b"MZ");
        bytes[60..64].copy_from_slice(&128u32.to_le_bytes());
        bytes[128..132].copy_from_slice(b"PE\0\0");
        bytes[132..134].copy_from_slice(&0x8664u16.to_le_bytes());
        bytes[134..136].copy_from_slice(&1u16.to_le_bytes());
        bytes[148..150].copy_from_slice(&240u16.to_le_bytes());
        bytes[152..154].copy_from_slice(&0x20bu16.to_le_bytes());
        bytes[260..264].copy_from_slice(&16u32.to_le_bytes());
        bytes[272..276].copy_from_slice(&0x1000u32.to_le_bytes());
        bytes[276..280].copy_from_slice(&40u32.to_le_bytes());
        bytes[392..400].copy_from_slice(b".rdata\0\0");
        bytes[400..404].copy_from_slice(&512u32.to_le_bytes());
        bytes[404..408].copy_from_slice(&0x1000u32.to_le_bytes());
        bytes[408..412].copy_from_slice(&512u32.to_le_bytes());
        bytes[412..416].copy_from_slice(&512u32.to_le_bytes());
        bytes[524..528].copy_from_slice(&0x1040u32.to_le_bytes());
        bytes[576..576 + name.len()].copy_from_slice(name.as_bytes());
        bytes
    }

    #[test]
    fn only_imported_libraries_are_copied_recursively_without_overwrite() -> Result<()> {
        let root = tempfile::tempdir()?;
        let folder = root.path().join("export");
        let template = root.path().join("template");
        fs::create_dir(&folder)?;
        fs::create_dir(&template)?;
        fs::write(folder.join("Game.exe"), pe("First.DLL"))?;
        fs::write(template.join("first.dll"), pe("second.dll"))?;
        fs::write(template.join("second.dll"), pe("kernel32.dll"))?;
        fs::write(template.join("unused.dll"), b"not imported")?;
        collect(&folder, "Game.exe", &template)?;
        assert!(folder.join("first.dll").is_file());
        assert!(folder.join("second.dll").is_file());
        assert!(!folder.join("unused.dll").exists());
        assert!(!folder.join("kernel32.dll").exists());
        fs::write(template.join("first.dll"), b"do not overwrite")?;
        collect(&folder, "Game.exe", &template)?;
        assert_eq!(fs::read(folder.join("first.dll"))?, pe("second.dll"));
        Ok(())
    }

    #[test]
    fn rejects_path_imports_and_invalid_binaries() -> Result<()> {
        let root = tempfile::tempdir()?;
        let path = root.path().join("Game.exe");
        fs::write(&path, pe("../escape.dll"))?;
        assert!(imports(&path).is_err());
        fs::write(&path, b"MZ invalid")?;
        assert!(imports(&path).is_err());
        Ok(())
    }

    #[test]
    fn rejects_mismatched_dependency_architecture() -> Result<()> {
        let root = tempfile::tempdir()?;
        let template = tempfile::tempdir()?;
        fs::write(root.path().join("Game.exe"), pe("wrong.dll"))?;
        let mut wrong = pe("kernel32.dll");
        wrong[132..134].copy_from_slice(&0xaa64u16.to_le_bytes());
        fs::write(template.path().join("wrong.dll"), wrong)?;
        assert!(collect(root.path(), "Game.exe", template.path()).is_err());
        Ok(())
    }
}

#[cfg(test)]
#[path = "export_dependencies_delay_tests.rs"]
mod delay_tests;
