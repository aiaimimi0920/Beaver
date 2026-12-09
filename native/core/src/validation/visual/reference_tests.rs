use super::{video_references, Reference};

fn declaration() -> Reference {
    Reference {
        path: "res://角色/Café.gd".into(),
        node: "/root/Scene/猫".into(),
        symbol: "Example".into(),
        source: "author".into(),
    }
}

#[test]
fn video_references_preserve_declared_duplicates_and_first_seen_order() {
    let original = declaration();
    let path = Reference {
        path: "res://角色/Cafe\u{0301}.gd".into(),
        ..original.clone()
    };
    let node = Reference {
        node: "/root/Scene/犬".into(),
        ..original.clone()
    };
    let symbol = Reference {
        symbol: "example".into(),
        ..original.clone()
    };
    let source = Reference {
        source: "runtime".into(),
        ..original.clone()
    };

    let declared = vec![original.clone(), original.clone(), path.clone()];
    let first = vec![original.clone(), node.clone(), path.clone(), symbol.clone()];
    let later = vec![
        node.clone(),
        source.clone(),
        original.clone(),
        symbol.clone(),
    ];
    let expected = vec![original.clone(), original, path, node, symbol, source];

    for _ in 0..8 {
        assert_eq!(
            video_references(&declared, first.iter().chain(&later)),
            expected
        );
    }
}

#[test]
fn video_references_keep_declarations_even_without_capture_references() {
    let declared = vec![declaration(), declaration()];
    assert_eq!(video_references(&declared, std::iter::empty()), declared);
    assert!(video_references(&[], std::iter::empty()).is_empty());
}
