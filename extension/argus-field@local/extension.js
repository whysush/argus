/* Argus taskbar field for GNOME Shell 42. It draws the idle field, reports its position, and starts the UI on a click. */
'use strict';

const { Clutter, GLib, GObject, St } = imports.gi;
const Main = imports.ui.main;

const ARGUS = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'argus']);
const POSITION_FILE = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'argus-field.json']);

const Field = GObject.registerClass(
class ArgusField extends St.BoxLayout {
    _init() {
        super._init({ style_class: 'argus-field', reactive: true, track_hover: true,
            y_align: Clutter.ActorAlign.CENTER, y_expand: false });
        const label = (text, style, expand) => {
            const item = new St.Label({ text, style_class: style, y_align: Clutter.ActorAlign.CENTER, x_expand: expand });
            this.add_child(item);
        };
        const cell = (text, style) => {
            const box = new St.Bin({ style_class: `argus-cell ${style}`, y_expand: true });
            box.set_child(new St.Label({ text, y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.CENTER }));
            this.add_child(box);
        };
        const divider = () => this.add_child(new St.Widget({ style_class: 'argus-divider', y_expand: true }));
        cell('●', 'argus-dot');
        divider();
        label('ask argus…', 'argus-text', true);
        label('⌃␣', 'argus-hint', false);
        divider();
        cell('◉', 'argus-mic');
        /* While the panel is open, its input window covers this widget, so presses are caught on the whole stage. */
        this._stageId = global.stage.connect('captured-event', (stage, event) => {
            if (event.type() !== Clutter.EventType.BUTTON_PRESS || !this.mapped)
                return Clutter.EVENT_PROPAGATE;
            const [x, y] = event.get_coords();
            const [left, top] = this.get_transformed_position();
            if (x < left || x >= left + this.width || y < top || y >= top + this.height)
                return Clutter.EVENT_PROPAGATE;
            return this._open(event);
        });
        this._report = 0;
        this.connect('notify::allocation', () => this._schedule());
        this.connect('notify::mapped', () => this._schedule());
    }

    /* Write the position after the layout has settled. The UI process reads it when the hotkey opens the panel. */
    _schedule() {
        if (this._report)
            return;
        this._report = GLib.timeout_add(GLib.PRIORITY_LOW, 400, () => {
            this._report = 0;
            if (this.mapped) {
                const [x, y] = this.get_transformed_position();
                GLib.file_set_contents(POSITION_FILE, JSON.stringify({ x: Math.round(x), y: Math.round(y) }));
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _open(event) {
        Main.overview.hide(); /* The overview would cover the panel. */
        const [x, y] = this.get_transformed_position();
        const [pointerX] = event.get_coords();
        try {
            GLib.spawn_async(null, [ARGUS, 'ui', '--field', `${Math.round(x)},${Math.round(y)}`,
                '--click', `${Math.round(pointerX - x)}`], null, GLib.SpawnFlags.SEARCH_PATH, null);
        } catch (error) {
            logError(error, 'argus-field');
        }
        return Clutter.EVENT_STOP;
    }

    stop() {
        global.stage.disconnect(this._stageId);
        if (this._report)
            GLib.source_remove(this._report);
        this._report = 0;
    }
});

class Extension {
    enable() {
        this._field = new Field();
        /* The end of the right box is directly left of the date in this Dash to Panel layout. */
        Main.panel._rightBox.add_child(this._field);
    }

    disable() {
        this._field.stop();
        this._field.destroy();
        this._field = null;
    }
}

function init() {
    return new Extension();
}
