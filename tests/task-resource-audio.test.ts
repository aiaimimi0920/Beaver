import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  taskAudioRangeContains,
  TaskResourceAudio,
} from "../src/ui/TaskResourceAudio";

test("the audio cursor can only be corrected inside a reported finite range", () => {
  const ranges: TimeRanges = {
    length: 2,
    start: (index) => [0, 4][index]!,
    end: (index) => [1, 6][index]!,
  };
  assert.equal(taskAudioRangeContains(ranges, 0), true);
  assert.equal(taskAudioRangeContains(ranges, 4.5), true);
  for (const value of [-1, 1, 3, 6, Infinity, Number.NaN])
    assert.equal(taskAudioRangeContains(ranges, value), false);
  assert.equal(taskAudioRangeContains({ ...ranges, length: 0 }, 0.5), false);
});

test("the task audio player retains its exact source and explicit controls", () => {
  const url = "http://beaver-asset.localhost/task-fixture/music/demo.wav";
  for (const visible of [true, false]) {
    const markup = renderToStaticMarkup(
      createElement(TaskResourceAudio, {
        url,
        name: "music/demo.wav",
        visible,
        onError: () => {},
      }),
    );
    assert.match(markup, /aria-label="music\/demo\.wav"/);
    assert.match(markup, /controls=""/);
    assert.ok(markup.includes(url));
    assert.doesNotMatch(markup, /autoplay/i);
  }
});
