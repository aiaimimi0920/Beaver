use super::{object_candidate_review::final_output_with, publication_fixture::*, run_fixture};
use crate::{
    object_catalog::ObjectFile,
    object_catalog_test_fixture::{capture_request, update_request, Fixture},
    object_registration,
    object_run_recovery::candidate,
    object_version_capture,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::{fs, path::Path};

pub(super) const MODEL: &str = "models/gate/triangle.GLB";
pub(super) const INDICES: [u8; 6] = [0, 0, 1, 0, 2, 0];
const INVALID: &str = "OBJECT_PUBLICATION_GLB_INVALID";

fn glb(chunks: &[(&[u8; 4], &[u8])]) -> Vec<u8> {
    let total = 12 + chunks.iter().map(|(_, data)| 8 + data.len()).sum::<usize>();
    let mut bytes = b"glTF".to_vec();
    bytes.extend(2u32.to_le_bytes());
    bytes.extend((total as u32).to_le_bytes());
    for (kind, data) in chunks {
        bytes.extend((data.len() as u32).to_le_bytes());
        bytes.extend_from_slice(*kind);
        bytes.extend_from_slice(data);
    }
    bytes
}

fn triangle_document() -> Value {
    json!({
        "asset":{"version":"2.0"},"buffers":[{"byteLength":42}],
        "bufferViews":[{"buffer":0,"byteLength":36,"target":34962},
                       {"buffer":0,"byteOffset":36,"byteLength":6,"target":34963}],
        "accessors":[{"bufferView":0,"componentType":5126,"count":3,"type":"VEC3",
                      "min":[0,0,0],"max":[1,1,0]},
                     {"bufferView":1,"componentType":5123,"count":3,"type":"SCALAR"}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0},"indices":1,"mode":4}]}],
        "nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0
    })
}

fn padded_manifest(document: &Value) -> Result<Vec<u8>> {
    let mut manifest = serde_json::to_vec(document)?;
    manifest.resize((manifest.len() + 3) & !3, b' ');
    Ok(manifest)
}

fn vertices() -> Vec<u8> {
    [0.0f32, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
        .into_iter()
        .flat_map(f32::to_le_bytes)
        .collect()
}

pub(super) fn external_triangle(index_uri: &str) -> Result<Vec<u8>> {
    let mut document = triangle_document();
    document["buffers"] = json!([{"byteLength":36},{"byteLength":6,"uri":index_uri}]);
    document["bufferViews"][1] = json!({"buffer":1,"byteLength":6,"target":34963});
    Ok(glb(&[
        (b"JSON", &padded_manifest(&document)?),
        (b"BIN\0", &vertices()),
    ]))
}

fn triangle(binary_len: usize, with_extra_chunk: bool) -> Result<Vec<u8>> {
    let manifest = padded_manifest(&triangle_document())?;
    let mut buffer = vertices();
    buffer.extend(INDICES);
    buffer.resize(binary_len, 0);
    let mut chunks: Vec<(&[u8; 4], &[u8])> = vec![(b"JSON", &manifest)];
    if binary_len > 0 {
        chunks.push((b"BIN\0", &buffer));
    }
    if with_extra_chunk {
        chunks.push((b"XTRA", &[0; 4]));
    }
    Ok(glb(&chunks))
}

pub(super) fn write_model(root: &Path, bytes: &[u8]) -> Result<()> {
    let file = root.join(MODEL);
    fs::create_dir_all(file.parent().unwrap())?;
    fs::write(file, bytes)?;
    Ok(())
}

pub(super) fn seed_accepted_model(f: &Fixture, bytes: &[u8], sidecars: &[&str]) -> Result<()> {
    write_model(f.temp.path(), bytes)?;
    let mut update = update_request(&f.object("hero")?, "existing-glb");
    update.files = [MODEL]
        .into_iter()
        .chain(sidecars.iter().copied())
        .map(|path| ObjectFile {
            path: path.into(),
            role: "resource".into(),
        })
        .collect();
    let object = object_registration::update(&f.runtime, &update)?.object;
    let captured =
        object_version_capture::capture(&f.runtime, &capture_request(&object, "capture-glb"))?;
    run_fixture::accept(f, "hero", captured.version_id.as_deref().unwrap())?;
    mutate(
        f,
        "object_task",
        "head",
        "/identity/baseline",
        json!({"basePolicy":"latestAccepted"}),
    )?;
    Ok(())
}

#[test]
fn publication_glb_accepts_valid_indexed_triangle_with_padding_and_optional_chunk() -> Result<()> {
    let f = fixture()?;
    let bytes = triangle(44, true)?;
    let candidate = final_output_with(&f, |root| write_model(root, &bytes))?;
    let approved = publication::publish(&f.runtime, &request(&f, &candidate)?)?;
    assert_eq!(approved.state, State::Published);
    assert_eq!(fs::read(f.temp.path().join(MODEL))?, bytes);
    assert_eq!(task_record(&f, "head")?.status, "accepted");
    Ok(())
}

#[test]
fn publication_glb_blocks_malformed_replacements_before_materializing() -> Result<()> {
    let valid = triangle(44, false)?;
    let mut truncated = valid.clone();
    truncated.pop();
    let mut invalid_json = valid.clone();
    invalid_json[20] = b'?';
    for (wrong, detail) in [
        (b"nonempty text renamed GLB".to_vec(), "不是 GLB 文件"),
        (truncated, "文件长度与 GLB 文件头不符"),
        (invalid_json, "JSON 区块无法解析"),
        (triangle(0, false)?, "实际 BIN 区块缺失或长度不符"),
        (triangle(40, false)?, "实际 BIN 区块缺失或长度不符"),
    ] {
        let f = fixture()?;
        seed_accepted_model(&f, &valid, &[])?;
        let before = f.object("hero")?;
        let candidate = final_output_with(&f, |root| write_model(root, &wrong))?;
        let report = candidate::prepare(&f.runtime, &candidate)?;
        assert!(report.rules.iter().all(|rule| rule.passed));
        let error = publication::preview(
            &f.runtime,
            &publication::ReviewTarget {
                project_id: candidate.project_id,
                target: candidate.target,
                review_request_id: candidate.request_id,
            },
        )
        .unwrap_err()
        .to_string();
        assert!(
            error.contains(INVALID) && error.contains(MODEL) && error.contains(detail),
            "{error}"
        );
        assert_eq!(f.object("hero")?, before);
        assert_eq!(fs::read(f.temp.path().join(MODEL))?, valid);
        assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
        assert_eq!(f.count("object_publication")?, 0);
    }
    Ok(())
}

#[test]
fn publication_glb_does_not_retroactively_block_an_unrelated_legacy_edit() -> Result<()> {
    let f = fixture()?;
    let legacy = b"preexisting invalid model";
    seed_accepted_model(&f, legacy, &[])?;
    let before = f.object("hero")?;
    let candidate = final_output_with(&f, |root| {
        fs::write(root.join("notes.txt"), "an unrelated edit")?;
        Ok(())
    })?;
    let approved = publication::publish(&f.runtime, &request(&f, &candidate)?)?;
    assert_eq!(approved.state, State::Published);
    assert_eq!(f.object("hero")?.versions.first(), before.versions.first());
    assert_eq!(fs::read(f.temp.path().join(MODEL))?, legacy);
    assert_eq!(
        fs::read_to_string(f.temp.path().join("notes.txt"))?,
        "an unrelated edit"
    );
    Ok(())
}
