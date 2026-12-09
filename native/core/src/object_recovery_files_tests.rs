use super::{verify_checkpoint_blob, verify_checkpoint_chain, CheckpointRead, Snapshot};
use crate::files::Files;
use anyhow::Result;
use sha2::{Digest, Sha256};
use std::{collections::BTreeSet, fs};

fn blob(files: &Files, contents: &[u8]) -> Result<String> {
    let hash = format!("{:x}", Sha256::digest(contents));
    let path = files.blob(&hash)?;
    fs::create_dir_all(path.parent().unwrap())?;
    fs::write(path, contents)?;
    Ok(hash)
}

#[test]
fn shared_historical_checkpoints_hash_each_real_file_once_per_pass() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let files = Files::new(temp.path().into());
    let model_bytes = 2 * 1024 * 1024;
    let texture_bytes = 512 * 1024;
    let delta_bytes = 256;
    let model = blob(&files, &vec![0x3f; model_bytes])?;
    let texture = blob(&files, &vec![0x7f; texture_bytes])?;
    let mut checkpoints = Vec::new();
    for pass in 0..8_u8 {
        let delta = blob(&files, &vec![pass; delta_bytes])?;
        checkpoints.push(Snapshot::from([
            ("model.glb".into(), model.clone()),
            ("copy.glb".into(), model.clone()),
            ("texture.png".into(), texture.clone()),
            ("changes.txt".into(), delta),
        ]));
    }

    let baseline = Snapshot::new();
    let chain = std::iter::once(&baseline)
        .chain(checkpoints.iter())
        .zip(checkpoints.iter());
    let mut hashed = BTreeSet::new();
    let mut bytes_hashed = 0;
    let current = verify_checkpoint_chain(
        &baseline,
        chain,
        CheckpointRead::IndependentForRecoveryAction,
        |hash| {
            assert!(hashed.insert(hash.to_owned()), "hashed {hash} twice");
            verify_checkpoint_blob(&files, hash)?;
            bytes_hashed += fs::metadata(files.blob(hash)?)?.len();
            Ok(())
        },
    )?;
    assert_eq!(current, checkpoints.last().unwrap());
    let old_hashes: usize = checkpoints
        .iter()
        .map(|checkpoint| checkpoint.values().collect::<BTreeSet<_>>().len())
        .sum();
    assert_eq!(old_hashes, 24);
    assert_eq!(hashed.len(), 10);
    assert_eq!(
        bytes_hashed,
        (model_bytes + texture_bytes + 8 * delta_bytes) as u64
    );

    // A verified digest is never a substitute for validating each later
    // checkpoint's paths or linkage, even when it contains no new bytes.
    let mut invalid = current.clone();
    invalid.insert("MODEL.GLB".into(), model);
    let invalid_path = verify_checkpoint_chain(
        &baseline,
        [(&baseline, current), (current, &invalid)],
        CheckpointRead::ReuseVerifiedBaselineForReadOnlyReport,
        |hash| verify_checkpoint_blob(&files, hash),
    );
    assert_eq!(
        invalid_path.unwrap_err().to_string(),
        "OBJECT_RECOVERY_INVALID_CHECKPOINT"
    );
    let broken_chain = verify_checkpoint_chain(
        &baseline,
        [(&baseline, current), (&baseline, current)],
        CheckpointRead::ReuseVerifiedBaselineForReadOnlyReport,
        |hash| verify_checkpoint_blob(&files, hash),
    );
    assert_eq!(
        broken_chain.unwrap_err().to_string(),
        "OBJECT_RECOVERY_INPUT_MISMATCH"
    );
    Ok(())
}

#[test]
fn report_shares_a_verified_baseline_but_recovery_actions_recheck_it() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let files = Files::new(temp.path().into());
    let mesh = blob(&files, &vec![0x3f; 4 * 1024 * 1024])?;
    let change = blob(&files, b"new delta")?;
    let baseline = Snapshot::from([("model.glb".into(), mesh.clone())]);
    let mut output = baseline.clone();
    output.insert("change.txt".into(), change.clone());

    for (read, expected) in [
        (
            CheckpointRead::IndependentForRecoveryAction,
            BTreeSet::from([change.as_str(), mesh.as_str()]),
        ),
        (
            CheckpointRead::ReuseVerifiedBaselineForReadOnlyReport,
            BTreeSet::from([change.as_str()]),
        ),
    ] {
        verify_checkpoint_blob(&files, &mesh)?;
        let mut reread = BTreeSet::new();
        let result = verify_checkpoint_chain(&baseline, [(&baseline, &output)], read, |hash| {
            reread.insert(hash.to_owned());
            verify_checkpoint_blob(&files, hash)
        })?;
        assert_eq!(result, &output);
        assert_eq!(
            reread.iter().map(String::as_str).collect::<BTreeSet<_>>(),
            expected
        );
    }
    Ok(())
}
