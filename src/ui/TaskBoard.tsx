import { useLayoutEffect, useRef, useState } from "react";
import type { Task } from "../shared/types";
import {
  boardColumns,
  directions,
  projectTaskBoard,
  taskDirection,
  taskAttention,
  type TaskDirection,
} from "../shared/task-board";
import { Icon } from "./Icon";
import { statusNames } from "./api";
import {
  applyBoardPositions,
  captureBoardPositions,
  defaultTaskBoardFilters,
  restoreBoardFocus,
  type TaskBoardBrowse,
} from "./task-board-browse";
import "./task-board.css";
import "./task-session.css";

export function TaskBoard({
  tasks,
  open,
  create,
  createLabel = "新任务",
  composing = false,
  browse,
}: {
  tasks: Task[];
  open: (id: string) => void;
  create: () => void;
  createLabel?: string;
  composing?: boolean;
  browse?: TaskBoardBrowse;
}) {
  const boardRef = useRef<HTMLElement>(null);
  const [{ query, direction }, setFilters] = useState(
    () => browse?.filters ?? defaultTaskBoardFilters,
  );
  const changeFilters = (
    nextQuery: string,
    nextDirection: TaskDirection | "all",
  ) => {
    const next = { query: nextQuery, direction: nextDirection };
    if (browse) browse.filters = next;
    setFilters(next);
  };
  const capture = () => {
    if (browse && boardRef.current)
      captureBoardPositions(boardRef.current, browse);
  };
  useLayoutEffect(() => {
    const board = boardRef.current;
    if (!browse || !board) return;
    applyBoardPositions(board, browse);
    restoreBoardFocus(board, browse);
    return () => {
      if (board.isConnected) captureBoardPositions(board, browse);
    };
  }, [browse]);
  const { columns, total } = projectTaskBoard(tasks, direction, query);
  return (
    <section className="creation-board" ref={boardRef}>
      <header className="board-toolbar">
        <input
          aria-label="搜索任务"
          data-board-search={browse ? "" : undefined}
          placeholder="搜索任务"
          value={query}
          onChange={(e) => changeFilters(e.target.value, direction)}
        />
        <select
          aria-label="筛选任务方向"
          value={direction}
          onChange={(e) =>
            changeFilters(query, e.target.value as TaskDirection | "all")
          }
        >
          <option value="all">全部方向</option>
          {Object.entries(directions).map(([id, info]) => (
            <option key={id} value={id}>
              {info.label}
            </option>
          ))}
        </select>
        {browse && (query || direction !== "all") && (
          <button
            type="button"
            onClick={() => {
              const board = boardRef.current;
              browse.reset();
              setFilters(defaultTaskBoardFilters);
              if (board) {
                applyBoardPositions(board, browse);
                board
                  .querySelector<HTMLInputElement>("input[data-board-search]")
                  ?.focus({ preventScroll: true });
              }
            }}
          >
            清除筛选
          </button>
        )}
        <span className="board-total">{total} 项</span>
        <button
          className={composing ? "" : "primary"}
          onClick={() => {
            capture();
            create();
          }}
        >
          <Icon name="add" />
          {createLabel}
        </button>
      </header>
      <div className="board-columns">
        {boardColumns.map((column) => {
          const items = columns[column.id];
          return (
            <section
              className={`board-column column-${column.id}`}
              key={column.id}
              aria-label={column.label}
            >
              <header>
                <span className="column-mark" />
                <h2>{column.label}</h2>
                <span>{items.length}</span>
              </header>
              <div
                className="board-cards"
                data-board-lane={browse ? column.id : undefined}
                onScroll={
                  browse
                    ? (event) => {
                        browse.offsets[column.id] =
                          event.currentTarget.scrollTop;
                      }
                    : undefined
                }
              >
                {items.map((task) => {
                  const direction = taskDirection(task);
                  const info = directions[direction];
                  const pending =
                    task.clarifications
                      ?.filter((item) => !item.answers)
                      .flatMap((item) => item.questions) ?? [];
                  return (
                    <button
                      key={task.id}
                      className={`board-card direction-${direction} ${task.status === "running" ? "is-running" : ""} ${taskAttention(task) ? "needs-attention" : ""}`}
                      data-board-task={browse ? task.id : undefined}
                      onClick={() => {
                        capture();
                        browse?.opened(task.id);
                        open(task.id);
                      }}
                      aria-label={`${task.title} · ${statusNames[task.status]}`}
                    >
                      <span className="direction-tag">
                        <Icon name={info.icon} />
                        {info.label}
                        {taskAttention(task) && (
                          <b className="task-attention">
                            ! {taskAttention(task)}
                          </b>
                        )}
                      </span>
                      <strong>{task.title}</strong>
                      {pending[0] && (
                        <span className="board-question">
                          {pending[0].question}
                        </span>
                      )}
                      <footer>
                        <span className={`card-status ${task.status}`}>
                          {task.accepted ? "已认可" : statusNames[task.status]}
                        </span>
                        <span>
                          {pending.length
                            ? `${pending.length} 个问题`
                            : task.subtaskIds?.length
                              ? `${task.subtaskIds.length} 个子任务`
                              : task.conflicts.length
                                ? `${task.conflicts.length} 个冲突`
                                : task.changes.length
                                  ? `${task.changes.length} 个文件`
                                  : ""}
                        </span>
                      </footer>
                    </button>
                  );
                })}
                {!items.length && (
                  <div className="board-empty">
                    {query || direction !== "all" ? "无匹配任务" : "暂无任务"}
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>
    </section>
  );
}
