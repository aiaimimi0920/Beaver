use crate::{
    arrangement::{arrange, Backing, Measure},
    studio::{Studio, Weather},
    synth::Voice,
};
use anyhow::{ensure, Result};
use serde::{
    de::{value::MapAccessDeserializer, MapAccess, Visitor},
    Deserialize, Deserializer,
};
use std::{fmt, marker::PhantomData, sync::Arc};

pub const MAX_BYTES: usize = 32 * 1024;
const MAX_BARS: usize = 32;

// serde structs also accept positional arrays. The score language requires
// named fields, including inside each bar, so an edit always has a stable key.
pub(crate) struct Object<T>(pub T);

impl<'de, T: Deserialize<'de>> Deserialize<'de> for Object<T> {
    fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
        struct Fields<T>(PhantomData<T>);
        impl<'de, T: Deserialize<'de>> Visitor<'de> for Fields<T> {
            type Value = Object<T>;
            fn expecting(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
                out.write_str("具名字段的乐谱对象")
            }
            fn visit_map<A: MapAccess<'de>>(self, map: A) -> Result<Self::Value, A::Error> {
                T::deserialize(MapAccessDeserializer::new(map)).map(Object)
            }
        }
        input.deserialize_map(Fields(PhantomData))
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Scale {
    Major,
    Minor,
    Dorian,
}

// Optional declarations may be omitted, but explicit null is not a value.
pub(crate) fn non_null<'de, T: Deserialize<'de>, D: Deserializer<'de>>(
    input: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(input).map(Some)
}

// Deserializing null as an absent field would silently accept v2 data in v1.
pub(crate) fn present<'de, T: Deserialize<'de>, D: Deserializer<'de>>(
    input: D,
) -> Result<Option<Object<T>>, D::Error> {
    non_null(input)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Score {
    format: String,
    bpm: u16,
    tonic: u8,
    scale: Scale,
    lead: String,
    #[serde(default, deserialize_with = "present")]
    studio: Option<Object<Studio>>,
    #[serde(default, deserialize_with = "present")]
    performance: Option<Object<crate::performance::Program>>,
    bars: Vec<Object<Bar>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Bar {
    pub root: u8,
    pub melody: Vec<[u8; 3]>,
    pub drums: String,
}

#[derive(Clone)]
pub struct Song {
    pub(crate) seed: u32,
    pub(crate) bowed: bool,
    pub(crate) custom_backing: bool,
    pub(crate) bpm: u16,
    pub(crate) bars: Arc<[Measure]>,
    pub(crate) weather: Option<Weather>,
    pub(crate) spacing: usize,
    pub(crate) performance: Option<Arc<crate::performance::Performance>>,
}

impl Song {
    pub fn compile(source: &str) -> Result<Self> {
        ensure!(source.len() <= MAX_BYTES, "乐谱超过 32 KiB");
        let Object(score): Object<Score> =
            serde_json::from_str(source).map_err(|e| anyhow::anyhow!("乐谱结构错误：{e}"))?;
        let (lead, studio) = match score.format.as_str() {
            "beaver.music/1" => {
                ensure!(
                    score.studio.is_none() && score.performance.is_none(),
                    "v1 不允许 studio 或 performance"
                );
                let voice = match score.lead.as_str() {
                    "glass" => Voice::Glass,
                    "reed" => Voice::Reed,
                    _ => anyhow::bail!("v1 lead 应为 glass 或 reed"),
                };
                (voice, None)
            }
            "beaver.music/2" => {
                let Some(Object(spec)) = score.studio else {
                    anyhow::bail!("v2 缺少 studio")
                };
                let palette = spec.compile(&score.lead)?;
                (Voice::Designed(palette.lead), Some(palette))
            }
            _ => anyhow::bail!("不支持的乐谱格式或版本"),
        };
        ensure!((60..=180).contains(&score.bpm), "bpm 应为 60–180");
        ensure!((48..=59).contains(&score.tonic), "tonic 应为 48–59");
        ensure!((1..=MAX_BARS).contains(&score.bars.len()), "需要 1–32 小节");
        let intervals = match score.scale {
            Scale::Major => [0, 2, 4, 5, 7, 9, 11],
            Scale::Minor => [0, 2, 3, 5, 7, 8, 10],
            Scale::Dorian => [0, 2, 3, 5, 7, 9, 10],
        };
        let pitch =
            |degree: u8| score.tonic + intervals[usize::from(degree % 7)] + 12 * (degree / 7);
        let custom = score
            .performance
            .as_ref()
            .and_then(|p| p.0.backing.as_ref());
        let custom_backing = custom.is_some();
        let full = Backing::full();
        let backing = custom.map_or(&full, |b| &b.0);
        backing.validate()?;
        let mut bars = Vec::with_capacity(score.bars.len());
        for (index, Object(bar)) in score.bars.iter().enumerate() {
            bar.validate(index + 1)?;
            bars.push(arrange(bar, lead, pitch, studio.as_ref(), backing));
        }
        let performance = if let Some(Object(program)) = score.performance {
            let palette = studio.as_ref().expect("only v2 can have a performance");
            let chords: Vec<_> = score
                .bars
                .iter()
                .map(|Object(b)| [b.root, b.root + 2, b.root + 4].map(pitch))
                .collect();
            Some(Arc::new(program.compile(palette, &chords)?))
        } else {
            None
        };
        Ok(Self {
            seed: studio.as_ref().map_or(0, |p| p.seed),
            bowed: studio.as_ref().is_some_and(|p| p.has_bow()),
            custom_backing,
            performance,
            bpm: score.bpm,
            bars: bars.into(),
            weather: studio.as_ref().map(|p| p.weather),
            spacing: studio.map_or(crate::RATE * 3 / 50, |p| p.spacing),
        })
    }

    pub fn bpm(&self) -> u16 {
        self.bpm
    }
    pub fn bar_count(&self) -> usize {
        self.bars.len()
    }
}

impl Bar {
    fn validate(&self, number: usize) -> Result<()> {
        ensure!(self.root <= 6, "第 {number} 小节：root 应为 0–6");
        ensure!(
            self.drums.len() == 16 && self.drums.bytes().all(|c| b".ksh".contains(&c)),
            "第 {number} 小节：drums 必须是 16 格，只允许 . k s h"
        );
        ensure!(
            self.melody.len() <= 16,
            "第 {number} 小节：旋律超过 16 个音"
        );
        let mut end = 0;
        for (i, &[step, degree, length]) in self.melody.iter().enumerate() {
            ensure!(
                step < 16 && step >= end && degree <= 14 && length > 0 && length <= 16-step,
                "第 {number} 小节第 {} 个音：应为 [起始格 0–15, 音级 0–14, 正时长]，顺序排列且不能重叠或跨小节",i+1
            );
            end = step + length;
        }
        Ok(())
    }
}
