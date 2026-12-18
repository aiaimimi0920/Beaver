use super::*;
use crate::Strike;

fn hit(force: f64, pan: f64) -> Action {
    Action::Strike(Strike::new("step".into(), force, pan).unwrap())
}

#[test]
fn force_pan_and_coincident_contacts_are_independent() {
    let mut raw = score();
    raw["performance"]["mixer"] =
        json!({"music":0,"ambience":0,"effects":100,"duck":0,"recover":150});
    let play = |raw: &Value, actions: Vec<Action>| {
        let mut live = Session::live(&raw.to_string()).unwrap();
        for action in actions {
            assert_eq!(live.input(action), Some(0));
        }
        let mut block = vec![[0.; 2]; 1024];
        live.render(&mut block, |_| {});
        block
    };
    let full = play(&raw, vec![hit(1., 0.)]);
    assert!(full == play(&raw, vec![Action::Trigger("step".into())]));
    assert!(full == play(&raw, vec![hit(0.5, 0.), hit(0.5, 0.)]));
    let left = play(&raw, vec![hit(0.25, -1.)]);
    let right = play(&raw, vec![hit(1., 1.)]);
    let both = play(&raw, vec![hit(0.25, -1.), hit(1., 1.)]);
    assert!(energy(&left) > 0.01 && energy(&right) > 12. * energy(&left));
    for ((l, r), b) in left.iter().zip(&right).zip(&both) {
        assert!(l[1].abs() < 1e-7 && r[0].abs() < 1e-7);
        assert!((b[0] - l[0]).abs() < 1e-7 && (b[1] - r[1]).abs() < 1e-7);
    }
    raw["performance"]["cues"][0]["pan"] = json!(50);
    assert!(full == play(&raw, vec![hit(1., -0.5)]));
    assert!(right == play(&raw, vec![hit(1., 1.)]));
    raw["studio"]["room"]["mix"] = json!(100);
    assert!(play(&raw, vec![hit(1., 0.)]) == play(&raw, vec![Action::Trigger("step".into())]));
}

#[test]
fn rejected_contacts_never_take_a_slot_or_change_the_clock() {
    for (f, p) in [
        (0., 0.),
        (-1., 0.),
        (1e-80, 0.),
        (1.00000001, 0.),
        (1., -1.00000001),
        (1., 1.00000001),
        (f64::NAN, 0.),
        (1., f64::INFINITY),
    ] {
        assert!(Strike::new("step".into(), f, p).is_none());
    }
    for data in [
        r#"["step",1,0]"#,
        r#"{"event":"step","force":0,"pan":0}"#,
        r#"{"event":"step","force":1.00000001,"pan":0}"#,
        r#"{"event":"step","force":1,"pan":-1.00000001}"#,
        r#"{"event":"step","force":1,"pan":0,"pan":1}"#,
        r#"{"event":"step","force":1,"pan":0,"file":"x"}"#,
        r#"{"event":"step","force":1}"#,
    ] {
        assert!(serde_json::from_str::<Action>(&format!(r#"{{"strike":{data}}}"#)).is_err());
    }
    let mut live = Session::live(&score().to_string()).unwrap();
    for name in ["pickup", "combo", "missing"] {
        assert_eq!(
            live.input(Action::Strike(Strike::new(name.into(), 1., 0.).unwrap())),
            None
        );
    }
    live.render(&mut [[0.; 2]], |_| {});
    let before = live.snapshot().unwrap();
    assert!(before.contains("beaver.clock/1"));
    for i in 0..MAX_CUES {
        assert_eq!(
            live.input(if i == 0 {
                Action::Trigger("pickup".into())
            } else {
                hit(0.6, 0.2)
            }),
            Some(1)
        );
    }
    assert_eq!(live.input(hit(1., 0.)), None);
    assert_eq!(before, live.snapshot().unwrap());
    live.render(&mut vec![[0.; 2]; PICKUP_FRAMES], |_| {});
    assert_eq!(live.input(hit(1., 0.)), Some(1 + PICKUP_FRAMES as u64));
    live.render(&mut [[0.; 2]], |_| {});
    let saved = live.snapshot().unwrap();
    assert!(Session::replay(&saved).is_ok());
    let mut take: Value = serde_json::from_str(&saved).unwrap();
    assert_eq!(take["events"].as_array().unwrap().len(), MAX_CUES + 1);
    take["events"][MAX_CUES][0] = json!(PICKUP_FRAMES);
    assert!(Session::replay(&take.to_string()).is_err());
}

#[test]
fn recorded_grid_and_retargeted_contacts_preserve_inputs_not_resolved_gains() {
    let mut raw = score();
    raw["performance"]["cues"][0]["grid"] = json!("beat");
    raw["studio"]["room"]["mix"] = json!(100);
    let mut live = Session::live(&raw.to_string()).unwrap();
    let mut data = vec![[0.; 2]; 66000];
    live.render(&mut data[..21], |_| {});
    assert_eq!(live.input(hit(0.37, -0.65)), Some(26666));
    live.render(&mut data[21..26666], |_| {});
    let prefix = live.snapshot().unwrap();
    assert!(prefix.contains("beaver.clock/4"));
    assert_eq!(
        Session::inspect_take(&prefix, || false).unwrap().unplayed,
        ["step"]
    );
    assert!(Session::replay(&prefix.replace("clock/4", "clock/1")).is_err());
    assert_eq!(live.input(hit(0.83, 0.9)), Some(26666));
    live.render(&mut data[26666..], |_| {});
    let saved = live.snapshot().unwrap();
    let play = |take: &str| {
        let mut player = Session::replay(take).unwrap();
        assert_eq!(player.input(hit(1., 0.)), None);
        let mut out = vec![[0.; 2]; 66000];
        for part in out.chunks_mut(733) {
            assert_eq!(player.render(part, |_| {}), part.len());
        }
        out
    };
    assert!(data == play(&saved));
    assert!(Session::rescore(&saved, RAIN).is_err());
    raw["performance"]["cues"][0]["pan"] = json!(80);
    raw["performance"]["cues"][0]["grid"] = json!("now");
    let changed = Session::rescore(&saved, &raw.to_string()).unwrap();
    assert!(data[..26666] != play(&changed)[..26666]);
    let events = |s: &str| serde_json::from_str::<Value>(s).unwrap()["events"].take();
    assert_eq!(events(&saved), events(&changed));
}
