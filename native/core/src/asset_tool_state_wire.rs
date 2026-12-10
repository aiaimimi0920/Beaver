//! Serialize only full model state replies, preserving the existing Value wire.
use crate::asset_work::Work;
use serde::{
    ser::{Error, SerializeMap, SerializeSeq},
    Serialize, Serializer,
};
use serde_json::{Map, Value};

pub(super) fn encode(shell: &Value, work: &Work) -> serde_json::Result<String> {
    serde_json::to_string(&StateWire { shell, work })
}

struct StateWire<'a> {
    shell: &'a Value,
    work: &'a Work,
}

fn object<E: Error>(value: &Value) -> Result<&Map<String, Value>, E> {
    value
        .as_object()
        .ok_or_else(|| E::custom("Expected a state projection object"))
}

impl Serialize for StateWire<'_> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let shell = object::<S::Error>(self.shell)?;
        let mut map = serializer.serialize_map(Some(shell.len()))?;
        for (key, value) in shell {
            if key == "work" {
                map.serialize_entry(
                    key,
                    &WorkWire {
                        shell: value,
                        work: self.work,
                    },
                )?;
            } else {
                map.serialize_entry(key, value)?;
            }
        }
        map.end()
    }
}

struct WorkWire<'a> {
    shell: &'a Value,
    work: &'a Work,
}
impl Serialize for WorkWire<'_> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let shell = object::<S::Error>(self.shell)?;
        let mut map = serializer.serialize_map(Some(shell.len()))?;
        // Use the same field order the active serde_json map uses elsewhere.
        for (key, value) in shell {
            match key.as_str() {
                "subtasks" => map.serialize_entry(key, &Rows(&self.work.subtasks))?,
                "attempts" => map.serialize_entry(key, &Rows(&self.work.attempts))?,
                _ => map.serialize_entry(key, value)?,
            }
        }
        map.end()
    }
}

struct Rows<'a, T>(&'a [T]);

impl<T: Serialize> Serialize for Rows<'_, T> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let mut seq = serializer.serialize_seq(Some(self.0.len()))?;
        for row in self.0 {
            // Materialize only one row through the canonical Value serializer
            // so ordering, escaping and numeric normalization stay identical.
            let row = serde_json::to_value(row).map_err(S::Error::custom)?;
            seq.serialize_element(&row)?;
        }
        seq.end()
    }
}
