//! Change only section boundaries, names and exact in-score references. The
//! soundtrack, bar order and track order (including variation seeds) stay put.
use super::{
    interaction::{offset, prepare},
    replace, Edit,
};
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use serde_json::{json, value::RawValue, Value};

#[derive(Deserialize)]
#[serde(
    rename_all = "camelCase",
    rename_all_fields = "camelCase",
    deny_unknown_fields
)]
enum Operation {
    RenameSection {
        from: String,
        to: String,
    },
    SplitSection {
        name: String,
        first_bars: u8,
        new_name: String,
        #[serde(default)]
        allow_change: bool,
    },
    MergeSections {
        left: String,
        right: String,
        #[serde(default)]
        allow_change: bool,
    },
    ResizeSections {
        left: String,
        right: String,
        first_bars: u8,
        #[serde(default)]
        allow_change: bool,
    },
}

#[derive(Deserialize)]
struct Section {
    name: String,
    bars: u8,
}

#[derive(Deserialize)]
struct Reference {
    section: Option<String>,
    signal: Option<String>,
}

#[derive(Deserialize)]
struct Layout {
    sections: Vec<Section>,
    tracks: Vec<Reference>,
    #[serde(default)]
    bindings: Vec<Reference>,
}

impl Layout {
    fn index(&self, name: &str) -> Result<usize> {
        self.sections
            .iter()
            .position(|s| s.name == name)
            .context("找不到指定的乐段")
    }

    fn unique(&self, name: &str) -> Result<()> {
        ensure!(
            (1..=24).contains(&name.len())
                && name != "all"
                && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
                && self.sections.iter().all(|s| s.name != name),
            "新段名应唯一，用 1–24 个字母、数字或下划线，不能为 all"
        );
        Ok(())
    }

    // Split keeps the same jump destination. Merge or resize moves the right
    // section's destination even when its name does not change.
    fn confirm(&self, left: &str, right: Option<&str>, allowed: bool) -> Result<()> {
        let mut changes = Vec::new();
        for (i, row) in self.tracks.iter().enumerate() {
            if row
                .section
                .as_deref()
                .is_some_and(|s| s == left || Some(s) == right)
            {
                changes.push(format!("第 {} 轨范围", i + 1));
            }
        }
        for row in &self.bindings {
            if right.is_some() && row.section.as_deref() == right {
                changes.push(format!(
                    "{} 跳段位置",
                    row.signal.as_deref().context("绑定缺少信号名")?
                ));
            }
        }
        ensure!(
            changes.is_empty() || allowed,
            "将改变{}，请先向用户确认，再传 allowChange:true",
            changes.join("、")
        );
        Ok(())
    }

    fn redirect(&self, edits: &mut Vec<Edit>, before: &str, after: &str) {
        for (table, rows) in [("tracks", &self.tracks), ("bindings", &self.bindings)] {
            for (i, row) in rows.iter().enumerate() {
                if row.section.as_deref() == Some(before) {
                    edits.push(Edit {
                        target: format!("/performance/{table}/{i}/section"),
                        value: json!(after),
                    });
                }
            }
        }
    }
}

fn length(i: usize, bars: u8) -> Edit {
    Edit {
        target: format!("/performance/sections/{i}/bars"),
        value: json!(bars),
    }
}

fn inside(first: u8, total: u8) -> Result<()> {
    ensure!(first > 0 && first < total, "分界两侧都必须保留至少一个小节");
    Ok(())
}

// Locate rows only after scalar substitution. A new right neighbour is
// inserted at the end of the left row and removing it also removes that comma.
fn splice(text: &mut String, index: usize, insert: Option<Value>) -> Result<()> {
    use std::collections::BTreeMap;
    let root: BTreeMap<String, &RawValue> = serde_json::from_str(text)?;
    let program: BTreeMap<String, &RawValue> = serde_json::from_str(root["performance"].get())?;
    let rows: Vec<&RawValue> = serde_json::from_str(program["sections"].get())?;
    let end = |i: usize| {
        let row = rows[i].get();
        offset(text, row).map(|start| start + row.len())
    };
    let at = end(index)?;
    if let Some(row) = insert {
        text.insert_str(at, &format!(",{row}"));
    } else {
        let until = end(index + 1)?;
        text.replace_range(at..until, "");
    }
    Ok(())
}

pub(super) fn apply(mut text: String, raw: Value) -> Result<(String, Vec<String>)> {
    let op: Operation = serde_json::from_value(raw).context("乐段修改参数无效")?;
    let before = text.len();
    prepare(
        &mut text,
        "sections",
        matches!(
            op,
            Operation::SplitSection { .. } | Operation::RenameSection { .. }
        ),
    )?;
    let created = before != text.len();
    #[derive(Deserialize)]
    struct Score {
        performance: Layout,
    }
    let layout = serde_json::from_str::<Score>(&text)?.performance;
    let mut edits = Vec::new();
    let mut structural = None;
    match op {
        Operation::RenameSection { from, to } => {
            let index = layout.index(&from)?;
            layout.unique(&to)?;
            edits.push(Edit {
                target: format!("/performance/sections/{index}/name"),
                value: json!(to),
            });
            layout.redirect(&mut edits, &from, &to);
        }
        Operation::SplitSection {
            name,
            first_bars,
            new_name,
            allow_change,
        } => {
            let index = layout.index(&name)?;
            let total = layout.sections[index].bars;
            ensure!(layout.sections.len() < 16, "最多 16 个乐段");
            layout.unique(&new_name)?;
            inside(first_bars, total)?;
            layout.confirm(&name, None, allow_change)?;
            edits.push(length(index, first_bars));
            structural = Some((
                index,
                Some(json!({"name":new_name,"bars":total-first_bars})),
            ));
        }
        Operation::ResizeSections {
            ref left,
            ref right,
            allow_change,
            ..
        }
        | Operation::MergeSections {
            ref left,
            ref right,
            allow_change,
        } => {
            let index = layout.index(left)?;
            ensure!(
                layout.index(right)? == index + 1,
                "请按谱面顺序选择相邻乐段"
            );
            let old = layout.sections[index].bars;
            let total = old + layout.sections[index + 1].bars;
            if let Operation::ResizeSections { first_bars, .. } = op {
                inside(first_bars, total)?;
                ensure!(old != first_bars, "乐段分界没有变化");
                edits.push(length(index, first_bars));
                edits.push(length(index + 1, total - first_bars));
            } else {
                edits.push(length(index, total));
                layout.redirect(&mut edits, right, left);
                structural = Some((index, None));
            }
            layout.confirm(left, Some(right), allow_change)?;
        }
    }
    let (mut result, mut updated) = replace(&text, &edits)?;
    if let Some((index, row)) = structural {
        splice(&mut result, index, row)?;
        updated.retain(|p| !p.starts_with("/performance/sections/"));
        updated.insert(0, "/performance/sections".to_owned());
    }
    if created {
        updated.insert(0, "/performance".to_owned());
    }
    Ok((result, updated))
}
