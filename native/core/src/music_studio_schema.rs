use serde_json::{json, Value};

fn range(low: i64, high: i64) -> Value {
    json!({"type":"integer","minimum":low,"maximum":high})
}

fn fields(properties: Value) -> Value {
    let keys = properties
        .as_object()
        .expect("static object schema")
        .keys()
        .collect::<Vec<_>>();
    json!({"type":"object","additionalProperties":false,"required":keys,"properties":properties})
}

pub(super) fn extend(mut score: Value) -> Value {
    let id = json!({"type":"string","pattern":"^[A-Za-z0-9_]{1,24}$"});
    let mut instrument = fields(json!({
        "id":id,
        "model":{"type":"string","enum":["string","bell","fm","bowed"]},
        "attack":range(1,400),"release":range(4,600),"decay":range(25,6000),
        "position":range(1,99),"material":range(0,100),"brightness":range(0,100),
        "pan":range(-100,100),"gain":range(1,150)
    }));
    instrument["properties"]["vibrato"] = range(0, 40);
    instrument["dependentSchemas"] = json!({
        "vibrato":{"properties":{"model":{"const":"bowed"}}}
    });
    let pickup = fields(json!({
        "instrument":id,"octave":range(0,2),"spacing":range(0,120),
        "tones":{"type":"array","minItems":3,"maxItems":3,"items":range(0,2)}
    }));
    let room = fields(json!({
        "size":range(1,60),"damping":range(0,100),"mix":range(0,100)
    }));
    let mut studio = fields(json!({
        "seed":range(0,u32::MAX as i64),"wind":range(0,100),"rain":range(0,100),
        "instruments":{"type":"array","minItems":1,"maxItems":12,"items":instrument},
        "pickup":pickup,"room":room
    }));
    studio["description"] = json!(concat!(
        "lead and pickup.instrument reference instrument IDs. Attack/release/decay/spacing in ms; levels in %. ",
        "Position: pluck point, FM depth or bow point (1 bridge, 99 fingerboard). Bowed: material raises resonances, decay settles pressure; only bowed permits vibrato (cents, default 18, 0 straight). ",
        "Room size in m; pickup tones use chord indices 0=root 1=third 2=fifth."
    ));
    score["properties"]["format"]["enum"] = json!(["beaver.music/2"]);
    score["properties"]["performance"] = performance(&id);
    score["properties"]["lead"] = id;
    score["properties"]["studio"] = studio;
    score["required"]
        .as_array_mut()
        .expect("static required fields")
        .push(json!("studio"));
    score
}

fn performance(id: &Value) -> Value {
    let section = fields(json!({"name":id,"bars":range(1,32)}));
    let track = fields(json!({
        "voice":id, "section":id,
        "layer":{"type":"string","enum":["both","explore","tension"]},
        "variation":{"type":"string","enum":["fixed","seeded","stream"]},
        "pulses":range(1,16), "rotation":range(0,15),"length":range(1,16),
        "degrees":{"type":"array","minItems":1,"maxItems":16,"items":range(0,2)},
        "register":range(0,2),"level":range(1,100)
    }));
    let gesture = fields(json!({
        "event":id,"voice":id,"grid":{"type":"string","enum":["now","beat","bar"]},
        "degrees":{"type":"array","minItems":3,"maxItems":3,"items":range(0,2)},
        "register":range(0,2),"gap":range(0,120),"level":range(1,100)
    }));
    let impact = fields(json!({
        "event":id,"grid":{"type":"string","enum":["now","beat","bar"]},
        "impact":{"type":"string","enum":["wood","ceramic","metal"]},
        "hz":range(80,2400),"hardness":range(0,100),"position":range(1,99),
        "decay":range(15,500),"pan":range(-100,100),"level":range(1,100)
    }));
    let cue = json!({"type":"object","oneOf":[gesture,impact]});
    let mut result = fields(json!({
        "intensity":range(0,100),
        "sections":{"type":"array","minItems":1,"maxItems":16,"items":section},
        "tracks":{"type":"array","maxItems":6,"items":track},
        "cues":{"type":"array","maxItems":8,"items":cue}
    }));
    let mut mixer = fields(json!({
        "music":range(0,100),"ambience":range(0,100),"effects":range(0,100),
        "duck":range(0,100),"recover":range(50,2000)
    }));
    mixer["description"] = json!("Music, weather, cues incl. pickup in %. Duck music by duck × effects from cue onset (8 ms attack), recover in ms after last cue. Muted effects disable duck.");
    result["properties"]["mixer"] = mixer;
    let mut backing = fields(json!({
        "explore":fields(json!({"pad":range(0,100),"bass":range(0,100),"pluck":range(0,100)})),
        "tension":fields(json!({"pad":range(0,100),"bass":range(0,100),"pluck":range(0,100),"drums":range(0,100)}))
    }));
    backing["description"] = json!("Built-in accompaniment only, by state: 100 original, 0 mute to replace with custom tracks. No drums in explore.");
    result["properties"]["backing"] = backing;
    result["properties"]["bindings"] = json!({
        "type":"array","maxItems":16,
        "description":"Unique BeaverMusic.dispatch(name,value=1) signals. Require state or section jump (next bar), range [intensity at 0, at 1] in % (target bus needs mixer), or cue event/pickup. Continuous: range only.",
        "items":{
            "type":"object","additionalProperties":false,"required":["signal"],"minProperties":2,
            "properties":{
                "signal":id,"state":{"type":"string","enum":["explore","tension"]},"section":id,
                "range":{"type":"array","minItems":2,"maxItems":2,"items":range(0,100)},
                "target":{"type":"string","enum":["music","ambience","effects"],
                    "description":"Requires mixer and range. Route range to this group rather than extra track intensity."},
                "cue":id
            }
        }
    });
    result["description"] = json!(concat!(
        "Unique sections cover all bars. Tracks: named section or all, intensity controls tracks only. ",
        "Rotate evenly spaced pulses; pulses * length <= 32. Cycle degrees (fixed), vary by score (seeded) or absolute bar (stream). ",
        "Unique events except pickup. now immediate, beat/bar next grid. Choose voice (instrument ID, three onset chord indices, octave register, gap ms) OR impact (one strike, fixed Hz, decay ms, hardness and contact position %)."
    ));
    result
}
