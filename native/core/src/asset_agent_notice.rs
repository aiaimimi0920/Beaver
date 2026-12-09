//! One execution's feedback nudge still reads the current committed row every tick.
use super::{notice_id, Context};
use crate::asset_task::State;
use anyhow::{anyhow, Context as _, Result};
use std::borrow::Cow;

const MAX_SAVED_BYTES: usize = 128 * 1024;
const QUERY: &str = "SELECT value FROM entities WHERE kind='asset-task' AND id=?1";

struct Saved {
    database: Box<str>,
    json: Box<str>,
    result: Option<Box<str>>,
}

pub(crate) struct FeedbackNoticeWatch<'a> {
    context: &'a Context,
    saved: Option<Saved>,
}

impl<'a> FeedbackNoticeWatch<'a> {
    pub(crate) fn new(context: &'a Context) -> Self {
        Self {
            context,
            saved: None,
        }
    }

    pub(crate) fn pending(&mut self) -> Result<Option<String>> {
        let result = self.read();
        if result.is_err() {
            self.saved = None;
        }
        result
    }

    fn read(&mut self) -> Result<Option<String>> {
        // The watch cannot be retargeted to another task or session. Checking
        // the file additionally rules out reuse if the locked Store is reopened
        // on another database. Unnamed databases are not memoized.
        let context = self.context;
        let client = &context.client;
        let store = context
            .store
            .lock()
            .map_err(|_| anyhow!("Database lock unavailable"))?;
        let database = store.connection.path().filter(|path| !path.is_empty());
        let mut statement = store.connection.prepare_cached(QUERY)?;
        let mut rows = statement.query([&client.task_id])?;
        let row = rows.next()?.context("Asset task is not enabled")?;
        let json: Cow<'_, str> = match row.get_ref(0)?.as_str() {
            Ok(text) => Cow::Borrowed(text),
            // Retain the normal Store error for a non-text or invalid UTF-8 row.
            Err(_) => Cow::Owned(row.get(0)?),
        };
        if let Some(saved) = self.saved.as_ref() {
            if database == Some(saved.database.as_ref()) && json.as_ref() == saved.json.as_ref() {
                return Ok(saved.result.as_deref().map(str::to_owned));
            }
        }
        self.saved = None;
        let state: State = serde_json::from_str(&json).context("invalid stored entity JSON")?;
        let result = notice_id(&state);
        if let Some(database) = database {
            let bytes = [
                database.len(),
                client.task_id.len(),
                client.project_id.len(),
                client.session_id.len(),
                json.len(),
                result.map_or(0, str::len),
            ]
            .into_iter()
            .fold(0_usize, usize::saturating_add);
            if bytes <= MAX_SAVED_BYTES {
                self.saved = Some(Saved {
                    database: database.into(),
                    json: json.as_ref().into(),
                    result: result.map(Into::into),
                });
            }
        }
        Ok(result.map(str::to_owned))
    }
}

#[cfg(test)]
#[path = "asset_agent_notice_tests.rs"]
mod tests;
