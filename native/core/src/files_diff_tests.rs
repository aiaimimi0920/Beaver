use super::{changes, Change, Snapshot};
use std::collections::BTreeSet;

fn reference(before: &Snapshot, after: &Snapshot) -> Vec<Change> {
    before
        .keys()
        .chain(after.keys())
        .collect::<BTreeSet<_>>()
        .into_iter()
        .filter(|path| before.get(*path) != after.get(*path))
        .map(|path| Change {
            path: path.clone(),
            before: before.get(path).cloned(),
            after: after.get(path).cloned(),
        })
        .collect()
}

#[test]
fn snapshot_diff_preserves_digest_values_path_identity_and_lexical_order() {
    let paths = ["A/mesh", "a/mesh", "empty.txt", "场景.gd"];
    // Enumerate all path-presence combinations, including empty inputs, final
    // additions/removals, matching digests, and same-path digest changes.
    for before_mask in 0..(1 << paths.len()) {
        for after_mask in 0..(1 << paths.len()) {
            let before = paths
                .iter()
                .enumerate()
                .filter(|(index, _)| before_mask & (1 << index) != 0)
                .map(|(_, path)| (path.to_string(), "old digest".to_owned()))
                .collect();
            let after = paths
                .iter()
                .enumerate()
                .filter(|(index, _)| after_mask & (1 << index) != 0)
                .map(|(index, path)| {
                    let hash = if index % 2 == 0 {
                        "new digest"
                    } else {
                        "old digest"
                    };
                    (path.to_string(), hash.to_owned())
                })
                .collect();
            assert_eq!(changes(&before, &after), reference(&before, &after));
        }
    }
}

#[test]
fn large_sparse_snapshot_diff_only_reports_additions_edits_and_removals() {
    let before: Snapshot = (0..100_000)
        .map(|index| (format!("assets/{index:06}.mesh"), "old digest".to_owned()))
        .collect();
    assert!(changes(&before, &before).is_empty());
    let mut after = before.clone();
    after.remove("assets/000001.mesh");
    after.insert("assets/055555.mesh".to_owned(), "new digest".to_owned());
    after.insert("assets/120000.mesh".to_owned(), "new digest".to_owned());
    let result = changes(&before, &after);
    assert_eq!(result.len(), 3);
    assert_eq!(result, reference(&before, &after));
}
