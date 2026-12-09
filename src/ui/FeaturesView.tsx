import { useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import type { Feature, Project } from "../shared/types";
import {
  featureCategories,
  featureCategory,
  recommendedFeatures,
} from "../shared/game-design";
import { call, type Run } from "./api";
import { Icon } from "./Icon";
import { suggestedBlueprintFeatures } from "../shared/project-blueprint";
import {
  useBlueprintDraft,
  type BlueprintDraftWorkspace,
} from "./blueprint-draft-workspace";
import { BlueprintActions } from "./BlueprintActions";
import { PlannedFeatures } from "./PlannedFeatures";
import { NprPackagePanel } from "./NprPackagePanel";
import {
  type FeatureAddSession,
  matchesFeatureAdd,
} from "./feature-add-session";
import { errorMessage } from "./notification-state";

const packageTabs = [
  { id: "planning", name: "功能包规划" },
  { id: "source", name: "源码包" },
] as const;
type PackageTab = (typeof packageTabs)[number]["id"];

export function FeaturesView({
  features,
  project,
  run,
  queued,
  drafts,
  additions,
}: {
  features: Feature[];
  project: Project;
  run: Run;
  queued: () => void;
  drafts: BlueprintDraftWorkspace;
  additions: FeatureAddSession;
}) {
  const [view, setView] = useState<PackageTab>("planning");
  const editor = useBlueprintDraft(project, drafts);
  const snapshot = () => additions.snapshot(project.id);
  const pending = useSyncExternalStore(additions.subscribe, snapshot, snapshot);
  const sourceVisit = useRef(Symbol());
  useLayoutEffect(
    () => () => {
      sourceVisit.current = Symbol();
    },
    [project.id],
  );
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [recommendedOnly, setRecommendedOnly] = useState(false);
  const hasDirection = !!(project.blueprint || project.design);
  const recommended = project.blueprint
    ? suggestedBlueprintFeatures(project.blueprint)
    : recommendedFeatures(project.design);
  const filtered = features.filter(
    (f) =>
      (!category || featureCategory(f) === category) &&
      (!hasDirection || !recommendedOnly || recommended.includes(f.id)) &&
      `${f.name} ${f.description}`
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );

  function selectTab(next: PackageTab) {
    if (next === view) return;
    sourceVisit.current = Symbol();
    setView(next);
  }

  function addFeature(feature: Feature) {
    if (view !== "source") return;
    const intent = additions.begin(project.id, feature);
    if (!intent) return;
    const origin = sourceVisit.current;
    const label = `${project.name} · ${feature.name}`;
    void run(async () => {
      try {
        const receipt = await call<unknown>("feature.add", {
          projectId: intent.projectId,
          featureId: intent.featureId,
        });
        if (!matchesFeatureAdd(intent, receipt))
          throw new Error(
            "无法核验任务回执。请先在创作页查看任务，再决定是否重试。",
          );
        if (sourceVisit.current === origin) queued();
      } catch (error: unknown) {
        throw new Error(`${label}：${errorMessage(error)}`);
      } finally {
        additions.finish(intent);
      }
    }, `${label}：接入 / 更新任务已创建`);
  }

  return (
    <div className="features-page">
      {"__TAURI__" in window && (
        <NprPackagePanel key={project.id} project={project} run={run} />
      )}
      <div className="blueprint-tabs" role="tablist" aria-label="功能包工作区">
        {packageTabs.map((item) => (
          <button
            key={item.id}
            id={`packages-tab-${item.id}`}
            role="tab"
            aria-selected={view === item.id}
            aria-controls={`packages-panel-${item.id}`}
            tabIndex={view === item.id ? 0 : -1}
            onClick={() => selectTab(item.id)}
            onKeyDown={(e) => {
              if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                e.preventDefault();
                const next = item.id === "planning" ? "source" : "planning";
                selectTab(next);
                document.getElementById(`packages-tab-${next}`)?.focus();
              }
            }}
          >
            {item.name}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`packages-panel-${view}`}
        aria-labelledby={`packages-tab-${view}`}
      >
        {view === "planning" ? (
          <>
            <BlueprintActions editor={editor} run={run} />
            <PlannedFeatures
              value={editor.value}
              features={features}
              change={editor.edit}
            />
          </>
        ) : (
          <>
            <div className="feature-filters">
              <input
                aria-label="搜索功能块"
                placeholder="搜索功能块"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <select
                aria-label="功能块分类"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                <option value="">全部分类</option>
                {featureCategories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              {hasDirection && (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={recommendedOnly}
                    onChange={(e) => setRecommendedOnly(e.target.checked)}
                  />
                  适合此项目
                </label>
              )}
            </div>
            <section className="feature-list">
              {filtered.map((f) => (
                <article className="feature-row" key={f.id}>
                  <span className="feature-icon">
                    <Icon name="features" />
                  </span>
                  <div>
                    <h3>
                      {f.name}
                      <small>v{f.version}</small>
                      {recommended.includes(f.id) && (
                        <small className="feature-recommended">推荐</small>
                      )}
                    </h3>
                    <p>{f.description}</p>
                  </div>
                  <button
                    type="button"
                    disabled={pending.has(f.id)}
                    aria-busy={pending.has(f.id)}
                    onClick={() => addFeature(f)}
                  >
                    {pending.has(f.id) ? "正在创建任务…" : "接入 / 更新"}
                  </button>
                </article>
              ))}
              {!filtered.length && <p className="muted">没有匹配的功能块</p>}
            </section>
            <details className="inline-help">
              <summary>更新规则</summary>
              <p className="muted">
                功能块提供源码与接入约束，由 Codex
                适配现有项目；不是勾选后已经完成的玩法。更新时保留定制，经你认可后更新采用版本。模板仍仅在创建时应用。
              </p>
            </details>
          </>
        )}
      </div>
    </div>
  );
}
