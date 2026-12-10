use super::*;

#[test]
fn opted_task_webm_keeps_explicit_and_unmarked_transport_contracts() {
    let mib = 1024 * 1024;
    let total = 56 * mib;
    let path = Path::new("output/scene.WEBM");
    let scope = AssetReadScope::WebViewPlayback;
    let (first, offset) = describe_read(path, total, Some("bytes=0-"), false, scope);
    assert_eq!(offset, 0);
    assert_eq!(first.status, 206);
    assert_eq!(first.length, 8 * mib);
    assert_eq!(
        first.content_range.as_deref(),
        Some("bytes 0-8388607/58720256")
    );
    let start = total - 18;
    let (tail, actual_offset) =
        describe_read(path, total, Some(&format!("bytes={start}-")), false, scope);
    assert_eq!((actual_offset, tail.length), (start, 18));

    for (path, length, range, head, scope) in [
        (path, total, Some("bytes=0-"), false, AssetReadScope::Task),
        (
            path,
            MIN_OPTED_TASK_WEBM_SIZE - 1,
            Some("bytes=0-"),
            false,
            scope,
        ),
        (path, total, Some("bytes=0-"), true, scope),
        (path, total, Some("bytes=1-9000000"), false, scope),
        (path, total, Some("bytes=-9000000"), false, scope),
        (path, total, Some("bytes=90000000-"), false, scope),
        (path, total, Some("bytes=0-6,8-9"), false, scope),
        (path, total, None, false, scope),
        (
            Path::new("output/voice.ogg"),
            total,
            Some("bytes=0-"),
            false,
            scope,
        ),
    ] {
        let (original, expected_start) = describe(path, length, range);
        let (reply, actual_start) = describe_read(path, length, range, head, scope);
        assert_eq!(actual_start, expected_start);
        assert_eq!(reply.status, original.status);
        assert_eq!(reply.content_type, original.content_type);
        assert_eq!(reply.content_range, original.content_range);
        assert_eq!(reply.length, original.length);
    }
}
