//! Synthetic custom template descriptors; no program is launched here.
use super::{collect, tests::pe, MAX_LIBRARIES};
use anyhow::Result;
use std::fs;

const DELAY_DIRECTORY: usize = 368;
const DELAY_TABLE_OFFSET: usize = 640;
const NAME_SECTION_OFFSET: usize = 1024;
const NAME_SECTION_RVA: u32 = 0x2000;
const ROW: usize = 32;

fn put_u32(bytes: &mut [u8], offset: usize, value: u32) {
    bytes[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
}

fn delayed_pe(eager: &str, imports: &[(u32, &str)]) -> Vec<u8> {
    let mut bytes = pe(eager);
    bytes.resize(1536, 0);
    bytes[134..136].copy_from_slice(&2_u16.to_le_bytes());
    // Place names in a different PE section from the descriptor table.
    bytes[432..440].copy_from_slice(b".dnames\0");
    put_u32(&mut bytes, 440, 512);
    put_u32(&mut bytes, 444, NAME_SECTION_RVA);
    put_u32(&mut bytes, 448, 512);
    put_u32(&mut bytes, 452, NAME_SECTION_OFFSET as u32);
    put_u32(&mut bytes, DELAY_DIRECTORY, 0x1080);
    put_u32(
        &mut bytes,
        DELAY_DIRECTORY + 4,
        ((imports.len() + 1) * ROW) as u32,
    );
    for (index, (attributes, name)) in imports.iter().enumerate() {
        let descriptor = DELAY_TABLE_OFFSET + index * ROW;
        let name_offset = index * 64;
        let name_file = NAME_SECTION_OFFSET + name_offset;
        let name_rva = NAME_SECTION_RVA + name_offset as u32;
        let address = if *attributes == 0 {
            0x400000 + name_rva
        } else {
            name_rva
        };
        put_u32(&mut bytes, descriptor, *attributes);
        put_u32(&mut bytes, descriptor + 4, address);
        bytes[name_file..name_file + name.len()].copy_from_slice(name.as_bytes());
    }
    bytes
}

#[test]
fn delayed_imports_from_the_selected_template_are_collected_transitively() -> Result<()> {
    let destination = tempfile::tempdir()?;
    let source = tempfile::tempdir()?;
    let output = destination.path();
    let template = source.path();
    let exe = delayed_pe(
        "first.dll",
        &[
            (1, "ArtworkCodec.DLL"),
            (1, "FIRST.DLL"),
            (1, "optional-not-installed.dll"),
            (0, "legacy-color.dll"),
        ],
    );
    fs::write(output.join("Game.exe"), &exe)?;
    let codec = delayed_pe("palette.dll", &[(1, "brush.dll")]);
    fs::write(template.join("ArtworkCodec.DLL"), &codec)?;
    let leaf = pe("kernel32.dll");
    for name in [
        "first.dll",
        "palette.dll",
        "brush.dll",
        "legacy-color.dll",
        "unrelated.dll",
    ] {
        fs::write(template.join(name), &leaf)?;
    }

    collect(output, "Game.exe", template)?;
    let mut entries = fs::read_dir(output)?
        .map(|entry| entry.map(|entry| entry.file_name().to_string_lossy().into_owned()))
        .collect::<std::io::Result<Vec<_>>>()?;
    entries.sort();
    assert_eq!(
        entries,
        [
            "Game.exe",
            "artworkcodec.dll",
            "brush.dll",
            "first.dll",
            "palette.dll"
        ]
    );
    assert_eq!(fs::read(output.join("Game.exe"))?, exe);
    assert_eq!(fs::read(output.join("artworkcodec.dll"))?, codec);
    for name in ["first.dll", "palette.dll", "brush.dll"] {
        assert_eq!(fs::read(output.join(name))?, leaf);
    }

    // A repeated collection verifies the already shipped library without overwriting it.
    fs::write(template.join("ArtworkCodec.DLL"), b"different source")?;
    collect(output, "Game.exe", template)?;
    assert_eq!(fs::read(output.join("artworkcodec.dll"))?, codec);
    Ok(())
}

#[test]
fn truncated_delay_directory_does_not_publish_dependencies() -> Result<()> {
    let destination = tempfile::tempdir()?;
    let source = tempfile::tempdir()?;
    let output = destination.path();
    let template = source.path();
    fs::write(template.join("first.dll"), pe("kernel32.dll"))?;
    fs::write(template.join("palette.dll"), pe("kernel32.dll"))?;
    for (attributes, size, expected) in [
        (1, ROW as u32, "Missing delay-load directory terminator"),
        (1, (ROW - 1) as u32, "Invalid delay-load directory size"),
        (
            1,
            ((MAX_LIBRARIES + 2) * ROW) as u32,
            "Invalid delay-load directory size",
        ),
        (2, (ROW * 2) as u32, "Unknown delay-load descriptor format"),
    ] {
        let mut exe = delayed_pe("first.dll", &[(attributes, "palette.dll")]);
        put_u32(&mut exe, DELAY_DIRECTORY + 4, size);
        fs::write(output.join("Game.exe"), exe)?;
        let error = collect(output, "Game.exe", template).unwrap_err();
        assert!(error.to_string().contains(expected), "{error:#}");
        assert_eq!(fs::read_dir(output)?.count(), 1);
    }
    Ok(())
}
