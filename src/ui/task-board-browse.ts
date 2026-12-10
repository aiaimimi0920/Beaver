import { boardColumns, type TaskDirection } from "../shared/task-board";

type Lane = (typeof boardColumns)[number]["id"];
type Filters = Readonly<{ query: string; direction: TaskDirection | "all" }>;
export const defaultTaskBoardFilters: Filters = { query: "", direction: "all" };

export class TaskBoardBrowse {
  filters = defaultTaskBoardFilters;
  offsets: Partial<Record<Lane, number>> = {};
  private origin?: string;
  private returnFocus?: string;

  opened(taskId: string) {
    this.origin = taskId;
    this.returnFocus = undefined;
  }

  returned() {
    this.returnFocus = this.origin;
    this.origin = undefined;
  }

  takeReturnFocus() {
    const taskId = this.returnFocus;
    this.returnFocus = undefined;
    return taskId;
  }

  reset() {
    this.filters = defaultTaskBoardFilters;
    this.offsets = {};
  }
}

const lane = (board: HTMLElement, id: Lane) =>
  board.querySelector<HTMLElement>(
    '.board-cards[data-board-lane="' + id + '"]',
  );

export function captureBoardPositions(
  board: HTMLElement,
  browse: TaskBoardBrowse,
) {
  for (const { id } of boardColumns) {
    const list = lane(board, id);
    if (list) browse.offsets[id] = list.scrollTop;
  }
}

export function applyBoardPositions(
  board: HTMLElement,
  browse: TaskBoardBrowse,
) {
  for (const { id } of boardColumns) {
    const list = lane(board, id);
    if (list) list.scrollTop = browse.offsets[id] ?? 0;
  }
}

export function restoreBoardFocus(board: HTMLElement, browse: TaskBoardBrowse) {
  const taskId = browse.takeReturnFocus();
  if (taskId === undefined) return;
  const selected = [
    ...board.querySelectorAll<HTMLButtonElement>("button[data-board-task]"),
  ].find((button) => button.dataset.boardTask === taskId);
  if (!selected) {
    board
      .querySelector<HTMLInputElement>("input[data-board-search]")
      ?.focus({ preventScroll: true });
    return;
  }
  // Keep the other lanes untouched. If the card changed lanes while open,
  // reveal it only when it is completely outside its new lane's viewport.
  const list = selected.parentElement;
  if (list) {
    const frame = list.getBoundingClientRect();
    const button = selected.getBoundingClientRect();
    if (button.top >= frame.bottom)
      list.scrollTop += button.bottom - frame.bottom;
    else if (button.bottom <= frame.top)
      list.scrollTop += button.top - frame.top;
  }
  selected.focus({ preventScroll: true });
}
