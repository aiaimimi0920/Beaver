import assert from "node:assert/strict";
import test from "node:test";
import { parseImportHistoryReceipt } from "../src/shared/object-import-history";
import { labelImportedObjects } from "../src/ui/object-preview/ObjectFileImportPanel";
import {
  filesReceipt,
  historyEntry,
  projectReceipt,
} from "./fixtures/object-import-history";

function duplicatedProject() {
  const entry = historyEntry("project");
  const receipt = projectReceipt(entry);
  const root = { ...receipt.versions[0]!, name: "Identical source name" };
  const dependency = {
    ...root,
    objectId: "dep",
    versionId: "dep-v1",
    components: [],
  };
  return {
    entry,
    receipt: {
      ...receipt,
      versions: [
        dependency,
        { ...root, versionId: "v0", name: "Older root name" },
        root,
        {
          ...dependency,
          versionId: "dep-v2",
          name: "Other dependency version",
        },
      ],
      identityMap: {
        ...receipt.identityMap,
        objects: { hero: "target-hero", dep: "target-dep" },
        versions: {
          v0: "target-v0",
          v1: "target-v1",
          "dep-v1": "target-dep-v1",
          "dep-v2": "target-dep-v2",
        },
      },
    },
  };
}

test("saved project labels only actual target IDs with the selected root and first frozen dependency", () => {
  const { entry, receipt } = duplicatedProject();
  const parsed = parseImportHistoryReceipt(receipt, "target", entry);
  const ids = ["target-hero", "target-dep", "unmapped"];
  const labels = labelImportedObjects(
    "target",
    entry.preparationId,
    "project",
    ids,
    parsed,
  );
  assert.deepEqual(
    [...labels],
    [
      [
        "target-hero",
        { kind: "root", name: "Identical source name", source: "hero/v1" },
      ],
      [
        "target-dep",
        {
          kind: "dependency",
          name: "Identical source name",
          source: "dep/dep-v1",
        },
      ],
    ],
  );
  assert.equal(
    labelImportedObjects(
      "target",
      entry.preparationId,
      "project",
      ["unmapped"],
      parsed,
    ).size,
    0,
  );
});

test("independently frozen sources that map to the same target never guess a root label", () => {
  const { entry, receipt } = duplicatedProject();
  const parsed = parseImportHistoryReceipt(
    {
      ...receipt,
      identityMap: {
        ...receipt.identityMap,
        objects: { hero: "target-ambiguous", dep: "target-ambiguous" },
      },
    },
    "target",
    entry,
  );
  assert.equal(
    labelImportedObjects(
      "target",
      entry.preparationId,
      "project",
      ["target-ambiguous"],
      parsed,
    ).size,
    0,
  );
});

test("different project, preparation and import kind cannot reuse saved display identity", () => {
  const { entry, receipt } = duplicatedProject();
  const parsed = parseImportHistoryReceipt(receipt, "target", entry);
  const ids = ["target-hero", "target-dep"];
  assert.equal(
    labelImportedObjects("other", entry.preparationId, "project", ids, parsed)
      .size,
    0,
  );
  assert.equal(
    labelImportedObjects("target", "other", "project", ids, parsed).size,
    0,
  );
  assert.equal(
    labelImportedObjects("target", entry.preparationId, "files", ids, parsed)
      .size,
    0,
  );
});

test("file groups own their result label and same relative paths use exact frozen source paths", () => {
  const entry = historyEntry("files");
  const receipt = filesReceipt(entry);
  const paths = [
    "Z:/offline/pack-a/textures/atlas.png",
    "Z:/offline/pack-b/textures/atlas.png",
  ];
  const parsed = parseImportHistoryReceipt(
    {
      ...receipt,
      source: {
        ...receipt.source,
        files: [
          ...receipt.source.files,
          ...paths.map((path) => ({
            ...receipt.source.files[0]!,
            sourcePath: path,
            path,
            relativePath: "textures/atlas.png",
          })),
        ],
      },
      identityMap: {
        ...receipt.identityMap,
        files: {
          ...receipt.identityMap.files,
          [paths[0]!]: "target-a",
          [paths[1]!]: "target-b",
        },
      },
    },
    "target",
    entry,
  );
  const labels = labelImportedObjects(
    "target",
    entry.preparationId,
    "files",
    ["target-file", "target-a", "target-group", "target-b"],
    parsed,
  );
  assert.deepEqual(
    [...labels],
    [
      ["target-group", { kind: "group", name: "Saved group", source: "group" }],
      [
        "target-a",
        { kind: "file", name: "textures/atlas.png", source: paths[0] },
      ],
      [
        "target-b",
        { kind: "file", name: "textures/atlas.png", source: paths[1] },
      ],
    ],
  );
});
