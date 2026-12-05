# Daily Todo

![alt text](todo.gif)

A small always-on-top desktop widget for daily and one-off tasks. Python + PySide6.
Made it as I couldn't afford to pay for those task management application subscriptions. Decided to make it with my time.

## Run

```bash
py todo.py
```

Or double-click **Daily Todo.vbs** — same thing with no console window behind it.
To start it at login, press `Win+R`, run `shell:startup`, and drop a shortcut to
the `.vbs` in that folder.

## Using it

| Action | How |
| --- | --- |
| Add a task | Type in the box, press `Enter` |
| Switch daily / one-off | Click the **Once** / **Daily** chip, or `Ctrl+D` |
| Tick a task | Click anywhere on the row |
| Untick | Click it again |
| Reorder by priority | Drag a row up or down |
| Make it a subtask | Drag the row right, under the task above it (drag left to undo) |
| Add a subtask directly | Start the text with `-`, e.g. `- book hotel` |
| Delete | Hover the row, click the `×` |
| Completed history | The `◷` button, or `Ctrl+H` |
| Light / dark | The `☀` / `☾` button, or `Ctrl+L` |
| Always-on-top | The `◉` button (green = pinned) |
| Move the window | Drag the top bar |
| Resize height | Drag the handle at the bottom |
| Clear input / leave history | `Esc` |

## How days work

- **Daily** tasks reappear unticked every morning. It just comes back fresh, no overdue label.
- **One-off** tasks stay on the list until you tick them. From the day after you
  added one, it carries over with an amber `2 days over` label that counts up.
- Ticked tasks stay visible, dimmed and struck through, for the rest of the day so
  you can see what you got done. They clear at midnight.

The window rolls over on its own at midnight — no need to restart it.

## Subtasks

Drag a task to the right and it tucks in under the task above it, one level deep.
The big task shows a `2/5` count, and turns **green** by itself once every subtask
is ticked. Clicking the big task ticks (or clears) all of its subtasks at once.

Ticked subtasks stay visible, struck through, for as long as their big task is still
open, so you can see the progress. Once the whole thing is green, it and all its
subtasks clear at midnight like any other finished task.

Dragging a big task moves its subtasks with it. Deleting it keeps the subtasks and
moves them out to the top level.

## Priority order

The list is in **your** order. Drag any row to move it; the others slide out of the
way and the new order is saved immediately. Tasks you've already ticked sink to the
bottom when the day rolls over. New tasks are added to the end of the outstanding
block.

That order is just the line order in `tasks.txt`, so you can also rearrange it in a
text editor while the app is closed.

## History

`◷` swaps the list for everything you've ever completed, newest day first, with a
count per day. Unticking something removes it from the log again, so it stays
honest.

## Data

Everything lives next to the script, as plain text.

**`tasks.txt`**, the live list, one task per line:

```
kind|id|created|done|parent|title
```

`kind` is `daily` or `once`. `parent` is the id of the task it's indented under,
empty for a top-level task. `done` is the completion date — for a daily task it's
the last day you ticked it, empty means not done. Completed one-off tasks stay in
the file as a record but drop off the list the next day. Line order is priority
order.

**`history.txt`**, the completion log, one line per tick:

```
date|kind|id|title
```

A daily task gets one line per day you complete it, which is the part `tasks.txt`
can't record on its own.

Both are safe to edit by hand while the app is closed.

**`settings.json`**, window position, height, theme, pin state, and your last
daily/once choice. Delete it to reset the window to the top-right of your screen.
