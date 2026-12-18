//! Declarative inputs, not scripts. Only the original signal and value go into takes.
use crate::{
    performance::identifier,
    score::{non_null as present, Object},
    Grid, Song, State,
};
use anyhow::{ensure, Result};
use serde::{Deserialize, Deserializer, Serialize};
use std::collections::BTreeSet;

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Dispatch {
    pub signal: String,
    #[serde(deserialize_with = "normalized")]
    pub value: f32,
}

pub(crate) fn normalized<'de, D: Deserializer<'de>>(d: D) -> Result<f32, D::Error> {
    let value = f64::deserialize(d)?;
    if !(0.0..=1.0).contains(&value) {
        return Err(serde::de::Error::custom("控制输入须为 0–1"));
    }
    Ok(value as f32)
}

pub(crate) fn input<'de, T: Deserialize<'de>, D: Deserializer<'de>>(d: D) -> Result<T, D::Error> {
    Object::deserialize(d).map(|Object(input)| input)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Binding {
    pub signal: String,
    #[serde(default, deserialize_with = "present")]
    pub state: Option<State>,
    #[serde(default, deserialize_with = "present")]
    pub section: Option<String>,
    #[serde(skip)]
    pub destination: Option<u32>,
    #[serde(default, deserialize_with = "present")]
    pub range: Option<[u8; 2]>,
    #[serde(default, deserialize_with = "present")]
    pub target: Option<crate::Bus>,
    #[serde(default, deserialize_with = "present")]
    pub cue: Option<String>,
}

pub(crate) fn compile(
    mut rules: Vec<Object<Binding>>,
    cues: &BTreeSet<String>,
    sections: &[(String, usize)],
    has_mixer: bool,
) -> Result<Vec<Binding>> {
    ensure!(rules.len() <= 16, "performance.bindings 最多 16 个游戏绑定");
    let mut names = BTreeSet::new();
    for (i, Object(rule)) in rules.iter_mut().enumerate() {
        let name = &rule.signal;
        ensure!(
            identifier(name) && names.insert(name),
            "bindings[{i}].signal 无效或重复"
        );
        ensure!(
            rule.state.is_some()
                || rule.section.is_some()
                || rule.range.is_some()
                || rule.cue.is_some(),
            "绑定 {name} 至少需要 state、section、range 或 cue 之一"
        );
        if let Some(section) = &rule.section {
            let Some(index) = sections.iter().position(|(id, _)| id == section) else {
                anyhow::bail!("绑定 {name} 的乐段 {section} 不存在");
            };
            rule.destination = Some(if index == 0 {
                0
            } else {
                sections[index - 1].1 as u32
            });
        }
        ensure!(
            rule.target.is_none() || (has_mixer && rule.range.is_some()),
            "绑定 {name} 的 target 需要 mixer 和 range"
        );
        if let Some([a, b]) = rule.range {
            ensure!(a <= 100 && b <= 100, "绑定 {name} 的 range 端点须为 0–100");
        }
        if let Some(cue) = &rule.cue {
            ensure!(
                cue == "pickup" || cues.contains(cue),
                "绑定 {name} 的音效 {cue} 不存在"
            );
        }
    }
    Ok(rules.into_iter().map(|Object(rule)| rule).collect())
}

pub(crate) struct Operations {
    pub state: Option<State>,
    pub destination: Option<u32>,
    pub level: Option<(Option<crate::Bus>, f32)>,
    pub effect: Option<(Option<usize>, Grid)>,
}

impl Song {
    pub(crate) fn bindings(&self) -> &[Binding] {
        self.performance.as_ref().map_or(&[], |p| &p.bindings)
    }

    pub(crate) fn resolve(&self, input: &Dispatch) -> Option<Operations> {
        if !(0.0..=1.0).contains(&input.value) {
            return None;
        }
        let rule = self.bindings().iter().find(|r| r.signal == input.signal)?;
        let level = rule.range.map(|[a, b]| {
            let (a, b) = (f64::from(a), f64::from(b));
            (
                rule.target,
                ((a + (b - a) * f64::from(input.value)) / 100.0) as f32,
            )
        });
        Some(Operations {
            level,
            state: rule.state,
            destination: rule.destination,
            effect: rule
                .cue
                .as_deref()
                .map(|name| self.effect(name).expect("compiled binding")),
        })
    }
}
