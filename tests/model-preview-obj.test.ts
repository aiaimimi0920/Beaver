import assert from "node:assert/strict";
import test from "node:test";
import {
  BoxGeometry,
  Color,
  Group,
  Mesh,
  MeshPhongMaterial,
  SRGBColorSpace,
} from "three";
import { applyObjDiffuse, listedObjMtl } from "../src/ui/model-preview-obj";

const path = "assets/样机/prop.obj";
const materialPath = "assets/样机/prop palette.mtl";

test("only one exact listed same-folder dependency authorizes an OBJ material read", () => {
  assert.equal(
    listedObjMtl(path, ["prop palette.mtl"], [materialPath]),
    materialPath,
  );
  assert.equal(
    listedObjMtl("prop.obj", ["palette.mtl"], ["palette.mtl"]),
    "palette.mtl",
  );
  for (const declaration of [
    undefined,
    "prop palette.mtl",
    ["prop palette.mtl", "other.mtl"],
    ['"prop palette.mtl"'], // Godot treats file-name quotes literally as unsupported.
    ["other/prop palette.mtl"],
    ["/prop palette.mtl"],
    ["../prop palette.mtl"],
    ["PROP palette.mtl"],
    ["prop palette.mtl#extra"],
  ])
    assert.equal(listedObjMtl(path, declaration, [materialPath]), undefined);
  assert.equal(
    listedObjMtl(path, ["prop palette.mtl"], ["different/prop palette.mtl"]),
    undefined,
  );
  assert.equal(
    listedObjMtl(path, ["prop palette.mtl"], [materialPath, materialPath]),
    undefined,
  );
  assert.equal(
    listedObjMtl(
      "assets/../prop.obj",
      ["prop palette.mtl"],
      ["assets/../prop palette.mtl"],
    ),
    undefined,
  );
});

const original = ["3c3c3c", "505050"];

function model(two = true) {
  const group = new Group();
  const materials = [
    new MeshPhongMaterial({ name: '"Ruby"', color: "#3c3c3c" }),
    new MeshPhongMaterial({ name: "Lagoon Surface", color: "#505050" }),
  ];
  for (const material of two ? materials : materials.slice(0, 1)) {
    group.add(new Mesh(new BoxGeometry(), material));
  }
  return {
    group,
    materials,
    colors: () => materials.map((material) => material.color.getHexString()),
  };
}

const palette =
  'newmtl "Ruby"\nKd .80 0.12 0.06\nKs 0 0 0\nd 1\n' +
  "newmtl Lagoon Surface\nKd .12 .72 .80\nKa 0 0 0\nKe 0 0 0\nTr 0\n";

test("well-defined diffuse colors use exact quoted/space material tags and are reversible", () => {
  const value = model();
  const undo = applyObjDiffuse(value.group, palette);
  assert(undo);
  assert.deepEqual(value.colors(), ["cc1f0f", "1fb8cc"]);
  undo();
  assert.deepEqual(value.colors(), original);
});

test("partial, textured, malformed, ambiguous or vertex-colored models retain all preview colors", () => {
  for (const contents of [
    'newmtl "Ruby"\nKd .8 0 0\n',
    palette + "map_Kd explicitly-unloaded.png\n",
    palette + "Tr 0.3\n",
    palette + "Kd 0.8 0.8 0.1\n",
    palette + 'newmtl "Ruby"\nKd 1 0 0\n',
    palette.replace('"Ruby"', "Ruby"),
    palette.replace("Kd .80", "KD .80"),
    palette.replace("Kd .80", "Kd 1.80"),
  ]) {
    const value = model();
    assert.equal(applyObjDiffuse(value.group, contents), undefined);
    assert.deepEqual(value.colors(), original);
  }
  const vertex = model();
  vertex.materials[0]!.vertexColors = true;
  assert.equal(applyObjDiffuse(vertex.group, palette), undefined);
  assert.deepEqual(vertex.colors(), original);
  const single = model(false);
  const undo = applyObjDiffuse(single.group, palette);
  assert(undo);
  assert.deepEqual(single.colors(), ["cc1f0f", original[1]]);
  undo();
});

test("known Wavefront opacity applies transactionally and restores material draw state", () => {
  for (const [declaration, expected] of [
    ["d 0.45", 0.45],
    ["Tr 0.55", 0.45],
    ["d 0", 0],
  ] as const) {
    const value = model();
    const ruby = value.materials[0]!;
    ruby.opacity = 0.82;
    const undo = applyObjDiffuse(
      value.group,
      palette.replace("d 1", declaration),
    );
    assert(undo);
    assert.deepEqual(value.colors(), ["cc1f0f", "1fb8cc"]);
    assert.ok(Math.abs(ruby.opacity - expected) < 1e-12);
    assert.equal(ruby.transparent, true);
    assert.equal(ruby.depthWrite, false);
    assert.equal(value.materials[1]!.opacity, 1);
    assert.equal(value.materials[1]!.transparent, false);
    assert.equal(value.materials[1]!.depthWrite, true);

    undo();
    assert.deepEqual(value.colors(), original);
    assert.equal(ruby.opacity, 0.82);
    assert.equal(ruby.transparent, false);
    assert.equal(ruby.depthWrite, true);
  }
});

test("ambiguous or unsupported opacity leaves every previous material state intact", () => {
  for (const declaration of [
    "d .4\nTr .2",
    "d .4\nd .4",
    "d -halo .4",
    "d 0.5 extra",
    "d -0.01",
    "Tr 2",
    "d NaN",
    "Tr 1e999",
    "d .5\nmap_d not-authorized.png",
  ]) {
    const value = model();
    const ruby = value.materials[0]!;
    assert.equal(
      applyObjDiffuse(value.group, palette.replace("d 1", declaration)),
      undefined,
    );
    assert.deepEqual(value.colors(), original);
    assert.equal(ruby.opacity, 1);
    assert.equal(ruby.transparent, false);
    assert.equal(ruby.depthWrite, true);
  }
});

test("ordinary OBJ emission restores the prior emissive and diffuse state without changing opacity", () => {
  const value = model();
  const [ruby, lagoon] = value.materials;
  ruby!.emissive.set("#182133");
  lagoon!.emissive.set("#093452");
  const before = value.materials.map((material) => material.emissive.toArray());

  const undo = applyObjDiffuse(
    value.group,
    palette.replace("Ke 0 0 0", "Ke .11 .73 .17"),
  );
  assert(undo);
  assert.deepEqual(value.colors(), ["cc1f0f", "1fb8cc"]);
  assert.deepEqual(ruby!.emissive.toArray(), before[0]);
  assert.deepEqual(
    lagoon!.emissive.toArray(),
    new Color().setRGB(0.11, 0.73, 0.17, SRGBColorSpace).toArray(),
  );
  assert.equal(lagoon!.opacity, 1);
  assert.equal(lagoon!.transparent, false);
  assert.equal(lagoon!.depthWrite, true);

  undo();
  assert.deepEqual(value.colors(), original);
  assert.deepEqual(
    value.materials.map((material) => material.emissive.toArray()),
    before,
  );
});

test("black emission stays compatible but ambiguous or unsupported emission keeps the whole palette unchanged", () => {
  const legacy = model();
  legacy.materials[1]!.emissive.set("#093452");
  const prior = legacy.materials[1]!.emissive.toArray();
  const undo = applyObjDiffuse(
    legacy.group,
    palette.replace("Ke 0 0 0", "Ke 0 0 0\nKe -0 0.0 0"),
  );
  assert(undo);
  assert.deepEqual(legacy.colors(), ["cc1f0f", "1fb8cc"]);
  assert.deepEqual(legacy.materials[1]!.emissive.toArray(), prior);
  undo();

  for (const declaration of [
    "Ke .11 .73 .17\nKe 0 0 0",
    "Ke 0 0 0\nKe .11 .73 .17",
    "Ke .11 .73 .17\nKe .11 .73 .17",
    "Ke .11 .73 .17\nmap_Ke not-authorized.png",
    "Ke -.11 .73 .17",
    "Ke .11 1.73 .17",
    "Ke .11 Infinity .17",
    "Ke .11 .73",
    "Ke .11 .73 .17 0",
    "Ke spectral unlisted.rfl",
  ]) {
    const value = model();
    value.materials[1]!.emissive.set("#093452");
    assert.equal(
      applyObjDiffuse(value.group, palette.replace("Ke 0 0 0", declaration)),
      undefined,
    );
    assert.deepEqual(value.colors(), original);
    assert.deepEqual(value.materials[1]!.emissive.toArray(), prior);
  }
});
