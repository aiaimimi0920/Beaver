use anyhow::{bail, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Reference {
    pub path: String,
    #[serde(default)]
    pub node: String,
    #[serde(default)]
    pub symbol: String,
    #[serde(default = "authored")]
    pub source: String,
}
fn authored() -> String {
    "author".into()
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(default, rename_all = "camelCase", deny_unknown_fields)]
pub struct Config {
    pub width: u32,
    pub height: u32,
    pub fps: u32,
    pub seed: u32,
    pub locale: String,
    #[serde(default)]
    pub saves: Vec<String>,
    #[serde(default = "threshold")]
    pub threshold: f64,
    #[serde(default)]
    pub masks: Vec<[u32; 4]>,
}
fn threshold() -> f64 {
    0.98
}
impl Default for Config {
    fn default() -> Self {
        Self {
            width: 960,
            height: 540,
            fps: 30,
            seed: 1,
            locale: "en".into(),
            saves: vec![],
            threshold: threshold(),
            masks: vec![],
        }
    }
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(tag = "kind", rename_all = "camelCase", deny_unknown_fields)]
pub enum Action {
    Wait {
        frames: u32,
    },
    Action {
        name: String,
        pressed: bool,
    },
    Key {
        code: u32,
        pressed: bool,
    },
    Click {
        node: String,
    },
    WaitFor {
        node: String,
        property: String,
        equals: Value,
        timeout: u32,
    },
    Capture,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct Step {
    pub id: String,
    #[serde(flatten)]
    pub action: Action,
    #[serde(default)]
    pub references: Vec<Reference>,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Definition {
    pub key: String,
    pub name: String,
    pub category: String,
    pub purpose: String,
    #[serde(default)]
    pub entry: String,
    #[serde(default)]
    pub task_ids: Vec<String>,
    #[serde(default)]
    pub config: Config,
    pub steps: Vec<Step>,
    #[serde(default)]
    pub video: bool,
    #[serde(default)]
    pub references: Vec<Reference>,
    #[serde(default)]
    pub retired_reason: String,
    #[serde(default)]
    pub roaming: Option<super::roaming::Roaming>,
}

pub fn relative(path: &str) -> Result<&str> {
    let path = path.strip_prefix("res://").unwrap_or(path);
    if path.is_empty()
        || path.contains(['\\', ':', '\0'])
        || path
            .split('/')
            .any(|s| s.is_empty() || s == "." || s == "..")
    {
        bail!("Invalid project relative path: {path}");
    }
    Ok(path)
}

impl Definition {
    pub fn validate(&self) -> Result<()> {
        if let Some(roaming) = &self.roaming {
            roaming.validate()?;
        }
        if self.key.is_empty()
            || self.key.len() > 100
            || !self
                .key
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
        {
            bail!("Flow key must contain 1-100 letters, digits, '-' or '_'");
        }
        if !["roaming", "feature", "ui", "task"].contains(&self.category.as_str())
            || self.name.trim().is_empty()
            || self.purpose.trim().is_empty()
        {
            bail!("Flow requires a category, name and purpose");
        }
        if !self.entry.is_empty() {
            relative(&self.entry)?;
        }
        let c = &self.config;
        if !(64..=3840).contains(&c.width)
            || !(64..=2160).contains(&c.height)
            || !(1..=60).contains(&c.fps)
            || !(0.8..=1.0).contains(&c.threshold)
            || c.locale.is_empty()
            || c.locale.len() > 40
        {
            bail!("Invalid capture configuration");
        }
        for path in &c.saves {
            relative(path)?;
        }
        let pixels = u64::from(c.width) * u64::from(c.height);
        let mut masked = 0u64;
        for [x, y, w, h] in &c.masks {
            if *w == 0
                || *h == 0
                || x.saturating_add(*w) > c.width
                || y.saturating_add(*h) > c.height
            {
                bail!("Invalid comparison mask");
            }
            // Clamp the sum: any full-frame total takes the same fallback.
            masked = (masked + u64::from(*w) * u64::from(*h)).min(pixels);
        }
        if masked * 2 >= pixels {
            // The sum counts overlaps repeatedly. A tight enclosing rectangle
            // can independently prove that the real mask covers less than half.
            let (left, top, right, bottom) = c.masks.iter().fold(
                (c.width, c.height, 0, 0),
                |(left, top, right, bottom), &[x, y, w, h]| {
                    (left.min(x), top.min(y), right.max(x + w), bottom.max(y + h))
                },
            );
            let enclosed = u64::from(right - left) * u64::from(bottom - top);
            if enclosed * 2 >= pixels {
                bail!("Comparison masks must leave at least half of the image visible");
            }
        }
        if self.steps.is_empty() || self.steps.len() > 500 {
            bail!("Expected 1-500 steps");
        }
        let mut ids = BTreeSet::new();
        let mut frames = 0;
        let mut captures = 0;
        for step in &self.steps {
            if step.id.is_empty() || step.id.len() > 100 || !ids.insert(&step.id) {
                bail!("Step IDs must be nonempty and unique");
            }
            match &step.action {
                Action::Wait { frames: n } if (1..=18000).contains(n) => frames += n,
                Action::WaitFor {
                    node,
                    property,
                    timeout,
                    ..
                } if !node.is_empty() && !property.is_empty() && (1..=18000).contains(timeout) => {
                    frames += timeout
                }
                Action::Action { name, .. } if !name.is_empty() => {}
                Action::Key { code, .. } if *code > 0 => {}
                Action::Click { node } if !node.is_empty() => {}
                Action::Capture => captures += 1,
                _ => bail!("Invalid step {}", step.id),
            }
            for reference in &step.references {
                validate_reference(reference)?;
            }
        }
        if captures == 0 || captures > 100 || frames > c.fps * 600 {
            bail!("Flow requires 1-100 capture points and a duration at most 10 minutes");
        }
        for reference in &self.references {
            validate_reference(reference)?;
        }
        Ok(())
    }

    pub fn signature(&self) -> Result<String> {
        super::repository::digest(&serde_json::json!({"entry":self.entry,"config":self.config,
            "steps":self.steps,"video":self.video,"runner":super::RUNNER_VERSION}))
    }
}

fn validate_reference(reference: &Reference) -> Result<()> {
    relative(&reference.path)?;
    if !["author", "runtime", "ai"].contains(&reference.source.as_str()) {
        bail!("Unknown reference source");
    }
    Ok(())
}

pub(super) const LOCALE_RUNNER: &str = "beaver-validation-3-startup-locale";

/// Preserve the default and nonstandard legacy settings. Pass only a language,
/// optionally followed by a script and/or region, to Godot's startup CLI.
pub(super) fn startup_locale(configured: &str) -> Option<&str> {
    if configured.eq_ignore_ascii_case("en") || configured.len() > 40 {
        return None;
    }
    let mut parts = configured.split(['-', '_']);
    let language = parts.next()?;
    if !(2..=3).contains(&language.len())
        || !language.bytes().all(|byte| byte.is_ascii_alphabetic())
    {
        return None;
    }

    let script =
        |value: &str| value.len() == 4 && value.bytes().all(|byte| byte.is_ascii_alphabetic());
    let region = |value: &str| match value.len() {
        2 => value.bytes().all(|byte| byte.is_ascii_alphabetic()),
        3 => value.bytes().all(|byte| byte.is_ascii_digit()),
        _ => false,
    };
    match (parts.next(), parts.next(), parts.next()) {
        (None, None, None) => Some(configured),
        (Some(value), None, None) if script(value) || region(value) => Some(configured),
        (Some(a), Some(b), None) if script(a) && region(b) => Some(configured),
        _ => None,
    }
}

pub(super) fn visual_runner_version(configured: &str) -> &'static str {
    if startup_locale(configured).is_some() {
        LOCALE_RUNNER
    } else {
        super::RUNNER_VERSION
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn flow_with_masks(width: u32, height: u32, masks: Vec<[u32; 4]>) -> Definition {
        serde_json::from_value(serde_json::json!({
            "key":"hud-overlap","name":"HUD test","category":"ui","purpose":"Compare rendered evidence",
            "steps":[{"id":"frame","kind":"capture"}],
            "config":{"width":width,"height":height,"masks":masks},
        }))
        .unwrap()
    }

    #[test]
    fn compact_overlapping_masks_can_prove_more_than_half_visible() {
        // The overlapping strips mask 28 * 64 pixels, not 48 * 64.
        flow_with_masks(64, 64, vec![[0, 0, 24, 64], [4, 0, 24, 64]])
            .validate()
            .unwrap();
        flow_with_masks(65, 65, vec![[0, 0, 24, 65], [8, 0, 24, 65]])
            .validate()
            .unwrap();
        flow_with_masks(64, 64, vec![[0, 0, 12, 64], [12, 0, 12, 64]])
            .validate()
            .unwrap();
        flow_with_masks(64, 64, vec![[63, 63, 1, 1]])
            .validate()
            .unwrap();
    }

    #[test]
    fn compact_mask_bound_keeps_half_and_invalid_geometry_strict() {
        for flow in [
            flow_with_masks(64, 64, vec![[0, 0, 64, 32]]),
            flow_with_masks(64, 64, vec![[0, 0, 24, 64], [24, 0, 8, 64]]),
            flow_with_masks(64, 64, vec![[0, 0, 25, 64], [9, 0, 25, 64]]),
            // Scattered masks have no safe enclosing-area proof.
            flow_with_masks(
                64,
                64,
                vec![[0, 0, 24, 40], [0, 0, 24, 40], [41, 35, 23, 29]],
            ),
            flow_with_masks(3840, 2160, vec![[0, 0, 1920, 2160]; 1024]),
        ] {
            assert_eq!(
                flow.validate().unwrap_err().to_string(),
                "Comparison masks must leave at least half of the image visible"
            );
        }
        for invalid in [[63, 0, 2, 1], [0, 0, 0, 1], [0, u32::MAX, 1, 2]] {
            assert_eq!(
                flow_with_masks(64, 64, vec![invalid])
                    .validate()
                    .unwrap_err()
                    .to_string(),
                "Invalid comparison mask"
            );
        }
    }

    #[test]
    fn validated_startup_locale_is_explicit_and_never_a_cli_flag() {
        for locale in ["ja", "ja_JP", "zh-Hant", "es_419", "fil_PH", "sr-Latn-RS"] {
            assert_eq!(startup_locale(locale), Some(locale));
            assert_eq!(visual_runner_version(locale), LOCALE_RUNNER);
        }
        for locale in [
            "",
            "en",
            "EN",
            "--help",
            "ja --script",
            "ja\nJP",
            "ja\0x",
            "ja__",
            "ja-",
            "ja/JP",
            "abcd",
            "zh_日本",
            "sr@latin",
            "ja-9a",
            "ja-abcdef",
            "ja-1",
            "ja-1234",
            "ja-JP-x-foo",
            "es_419_AAAAAAAA_BBBBBBBB_CCCCCCCC_DDDDDDDD",
        ] {
            assert_eq!(startup_locale(locale), None);
            assert_eq!(visual_runner_version(locale), super::super::RUNNER_VERSION);
        }
    }
}
