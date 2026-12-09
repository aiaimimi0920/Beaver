use super::{for_project, RunSummary};
use crate::validation::{model::Run, operations::public_run};
use anyhow::Result;
use serde_json::{json, Value};

fn fixture(id: &str, project: &str, created: &str, kind: &str) -> Value {
    json!({
        "id": id, "projectId": project, "taskId": "task-1", "releaseId": "release-1", "kind": kind,
        "managed": true, "createdAt": created, "finishedAt": "finish", "snapshotId": "snap",
        "snapshot": {"scripts/player.gd": "digest-1", "project.godot": "digest-2"},
        "flow": null, "baselineId": "known-baseline", "runnerVersion": "runner",
        "engineVersion": "4.5", "status": "completed", "phase": "completed", "completedSteps": 4,
        "verdict": "needsReview", "error": "diagnostic", "log": "retained in run detail only",
        "evidence": [{
            "id": "image-1", "file": "frame.png", "sha256": "hash", "kind": "image",
            "point": "capture", "start": 2.0, "end": 2.0, "references": [],
            "state": {"scene": "res://main.tscn", "bulk": [1,2,3]}
        }],
        "code": {
            "gutVersion": "9.4.0", "directories": ["tests"], "passed": 0, "failed": 1,
            "skipped": 0, "exitCode": 1, "reportSha256": "report", "outputSha256": "process",
            "cases": [{"name": "test_npc", "file": "tests/test_npc.gd", "status": "fail",
                "assertions": 4, "message": "这是保留在列表中的原始断言正文"}]
        },
        "judgments": [{"verdict": "needsReview", "reason": "comparison"}],
        "confirmations": [{"source": "user", "evidenceIds": ["image-1"], "at": "test"}]
    })
}

fn legacy_listing(run: &Run) -> Result<Value> {
    let mut existing = public_run(run)?;
    existing["log"] = json!("");
    existing["evidenceCount"] = json!(run.evidence.len());
    existing["evidence"] = json!([]);
    Ok(existing)
}

#[test]
fn history_projection_matches_existing_code_visual_and_legacy_rows() -> Result<()> {
    let code = fixture("code-run", "project", "01", "code");
    let mut visual = fixture("visual-run", "project", "02", "visual");
    visual["code"] = Value::Null;
    visual["flow"] = json!({
        "id": "flow-1", "projectId": "project", "revision": 3, "updatedAt": "update",
        "definition": {"key": "play", "name": "Replay", "category": "feature", "purpose": "Check play",
            "taskIds": ["task-1"], "steps": [{"kind": "capture", "id": "frame"}]}
    });
    visual["evidence"].as_array_mut().unwrap().clear();
    visual["snapshot"].as_object_mut().unwrap().clear();
    visual.as_object_mut().unwrap().remove("managed");
    let mut legacy = code.clone();
    let report = legacy["code"].as_object_mut().unwrap();
    report.remove("reportSha256");
    report.remove("outputSha256");
    report.remove("exitCode");
    for saved in [code, visual, legacy] {
        let input = serde_json::to_string(&saved)?;
        let run: Run = serde_json::from_str(&input)?;
        let summary: RunSummary = serde_json::from_str(&input)?;
        let expected = legacy_listing(&run)?;
        let actual = serde_json::to_value(summary)?;
        assert_eq!(actual, expected);
        assert_eq!(actual["code"]["cases"], saved["code"]["cases"]);
        let detail = public_run(&run)?;
        assert_eq!(detail["log"], saved["log"]);
        assert_eq!(detail["evidence"], saved["evidence"]);
    }
    Ok(())
}

#[test]
fn history_keeps_project_order_ties_and_limit() -> Result<()> {
    let rows = [
        fixture("unrelated", "other", "99", "code"),
        fixture("object-preview", "project", "99", "objectPreview"),
        fixture("older", "project", "00", "code"),
        fixture("first-on-tie", "project", "99", "code"),
        fixture("second-on-tie", "project", "99", "visual"),
    ]
    .into_iter()
    .chain((0..201).map(|iteration| fixture(&format!("row-{iteration}"), "project", "05", "code")))
    .map(serde_json::from_value)
    .collect::<Result<Vec<RunSummary>, _>>()?;
    let projected = for_project(rows, "project");
    assert_eq!(projected.len(), 200);
    let ids: Vec<_> = projected.iter().map(|run| run.id.as_str()).collect();
    assert_eq!(ids[..3], ["first-on-tie", "second-on-tie", "row-0"]);
    assert_eq!(ids[199], "row-197");
    assert!(!ids.contains(&"unrelated"));
    assert!(!ids.contains(&"object-preview"));
    Ok(())
}
