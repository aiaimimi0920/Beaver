//! Standard resource declarations shared by textual and binary glTF.
use anyhow::{ensure, Result};
use serde::Deserialize;

#[derive(Deserialize)]
pub(crate) struct Document {
    asset: Option<Asset>,
    #[serde(default)]
    buffers: Vec<Resource>,
    #[serde(default)]
    images: Vec<Resource>,
}

#[derive(Deserialize)]
struct Asset {
    version: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Resource {
    uri: Option<String>,
    byte_length: Option<u64>,
}

impl Document {
    pub(crate) fn version(&self) -> Option<&str> {
        self.asset.as_ref().map(|asset| asset.version.as_str())
    }

    pub(super) fn binary_buffer_length(&self) -> Result<Option<u64>> {
        ensure!(
            self.buffers
                .iter()
                .all(|buffer| buffer.byte_length.is_some()),
            "缓冲缺少字节长度声明"
        );
        // Only a URI-less first buffer is backed by the container's BIN chunk.
        let length = self
            .buffers
            .first()
            .filter(|buffer| buffer.uri.is_none())
            .and_then(|buffer| buffer.byte_length);
        ensure!(length != Some(0), "内嵌缓冲的声明长度不能为零");
        Ok(length)
    }

    pub(crate) fn external_uris(&self) -> impl Iterator<Item = (&str, u64, bool)> {
        self.buffers
            .iter()
            .map(|buffer| (buffer, buffer.byte_length.unwrap_or(1).max(1), false))
            .chain(self.images.iter().map(|image| (image, 1, true)))
            .filter_map(|(resource, bytes, image)| {
                resource.uri.as_deref().map(|uri| (uri, bytes, image))
            })
    }
}
