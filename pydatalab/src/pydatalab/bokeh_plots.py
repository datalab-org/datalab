import html
import json
import warnings
from collections.abc import Sequence

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from bokeh.events import DoubleTap, MouseWheel
from bokeh.layouts import column, gridplot
from bokeh.models import (
    BoxZoomTool,
    Button,
    ColorBar,
    ColorMapper,
    ColumnDataSource,
    CrosshairTool,
    CustomJS,
    DataTable,
    HoverTool,
    Legend,
    LegendItem,
    LinearColorMapper,
    Range1d,
    TableColumn,
    WheelZoomTool,
)
from bokeh.models.widgets import Dropdown, Select
from bokeh.models.widgets.inputs import TextInput
from bokeh.palettes import Category10, Cividis256, Dark2, Viridis256
from bokeh.plotting import figure
from bokeh.themes import Theme
from scipy.signal import find_peaks

from .utils.plotting import generate_unique_labels

FONTSIZE = "12pt"
TYPEFACE = "Helvetica, sans-serif"
COLORS = Dark2[8]
TOOLS = "box_zoom, reset, tap, crosshair, save"

SELECTABLE_CALLBACK_x = """
  var column = cb_obj.value;
  if (circle1) {circle1.glyph.x.field = column;}
  if (line1) {line1.glyph.x.field = column;}
  source.change.emit();
  xaxis.axis_label = column;
"""
SELECTABLE_CALLBACK_y = """
  var column = cb_obj.value;
  if (circle1) {circle1.glyph.y.field = column;}
  if (line1) {line1.glyph.y.field = column;}
  source.change.emit();
  yaxis.axis_label = column;
"""
SCALE_Y_ON_WHEEL_CALLBACK = """
  // Only scale while the toggle is enabled (Bokeh 2.4 does not expose runtime
  // tool selection to CustomJS, so we drive this with our own toggle button).
  if (!state.data['enabled'][0]) { return; }

  // Multiplicatively scale every y-column about its per-series baseline (its
  // minimum) so peaks grow/shrink from the baseline on scroll. Each tick is
  // multiplicative, so a flurry of scrolls compounds (1.1^N) for a logarithmic
  // feel. The (cheap) target update happens on every event, while the (more
  // expensive) rewrite of the source arrays is debounced so rapid scrolls
  // collapse into a single update once scrolling pauses.
  const factor = (cb_obj.delta > 0) ? 1.1 : 1.0 / 1.1;
  if (state._target === undefined) { state._target = state.data['scale'][0]; }
  state._target *= factor;
  if (state._target < 1e-6) { state._target = 1e-6; }

  if (state._timeout) { clearTimeout(state._timeout); }
  state._timeout = setTimeout(() => {
    const scale = state._target;
    state.data['scale'][0] = scale;
    for (const src of sources) {
      // Cache the unscaled values (and per-series baseline) once, so repeated
      // scrolls compose from the original data rather than accumulating drift
      if (src._scale_orig === undefined) {
        src._scale_orig = {};
        src._scale_base = {};
        for (const col of columns) {
          if (src.data[col] === undefined) { continue; }
          const arr = Array.from(src.data[col]);
          let mn = Infinity;
          for (let i = 0; i < arr.length; i++) {
            if (arr[i] < mn) { mn = arr[i]; }
          }
          src._scale_orig[col] = arr;
          src._scale_base[col] = mn;
        }
      }
      for (const col of columns) {
        const orig = src._scale_orig[col];
        if (orig === undefined) { continue; }
        const base = src._scale_base[col];
        const out = new Float64Array(orig.length);
        for (let i = 0; i < orig.length; i++) {
          out[i] = base + scale * (orig[i] - base);
        }
        src.data[col] = out;
      }
      src.change.emit();
    }
  }, 50);
"""
GENERATE_CSV_CALLBACK = """
  let columns = Object.keys(source.data);
  console.log(columns);
  // Add double quotes around each column name
  const values = columns.map((column, i) => source.data[column]);
  columns = columns.map((column) => '"' + column + '"');
  var csvContent = "data:text/csv;charset=utf-8," + columns.join(",") + "\\n"
  // loop over columns and add each row value one at a time
  for (var i = 0; i < values[0].length; i++) {
      csvContent = csvContent + values.map((row) => row[i]).join(",") + "\\n";
  };
  const encodedUri = encodeURI(csvContent);
  const link = document.createElement("a");
  link.setAttribute("href", encodedUri);
  link.setAttribute("download", "data.csv");
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
"""
GENERATE_XY_CALLBACK = """
  let columns = Object.keys(source.data);
  console.log(columns);

  let x_column = '2θ (°)';
  let y_column = 'intensity';

  if (!columns.includes(x_column)) {
    x_column = columns[0];
  }
  if (!columns.includes(y_column)) {
    y_column = columns[columns.includes('intensity') ? columns.indexOf('intensity') : 1];
  }

  const x_values = source.data[x_column];
  const y_values = source.data[y_column];

  var xyContent = "data:text/plain;charset=utf-8,";

  const filename = source.data.original_filename ? source.data.original_filename[0] : 'unknown';
  const wavelength = source.data.wavelength ? source.data.wavelength[0] : 'unknown';
  const item_id = source.data.item_id ? source.data.item_id[0] : 'unknown';

  xyContent += "' Generated by datalab from file " + filename + ", wavelength " + wavelength + " for sample " + item_id + "\\n";

  for (var i = 0; i < x_values.length; i++) {
    xyContent += x_values[i].toFixed(5) + "\\t" + y_values[i].toFixed(3) + "\\n";
  }

  const encodedUri = encodeURI(xyContent);
  const link = document.createElement("a");
  link.setAttribute("href", encodedUri);
  link.setAttribute("download", filename + ".xy");
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
"""

style = {
    "attrs": {
        # apply defaults to Figure properties
        "Figure": {
            "toolbar_location": "above",
            "outline_line_color": None,
            "min_border_right": 10,
        },
        "Title": {
            "text_font_size": FONTSIZE,
            "text_font_style": "bold",
            "text_font": TYPEFACE,
        },
        # apply defaults to Axis properties
        "Axis": {
            "axis_label_text_font": TYPEFACE,
            "axis_label_text_font_style": "normal",
            "axis_label_text_font_size": FONTSIZE,
            "major_tick_in": 0,
            "minor_tick_out": 0,
            "minor_tick_in": 0,
            "axis_line_color": "#CAC6B6",
            "major_tick_line_color": "#CAC6B6",
            "major_label_text_font_size": FONTSIZE,
            "axis_label_standoff": 15,
        },
        # apply defaults to Legend properties
        "Legend": {
            "background_fill_alpha": 0.8,
        },
    }
}


def _get_xrd_export_dropdown(source) -> Dropdown:
    """Create a dropdown export menu for XRD data."""
    dropdown_menu = [
        (".csv", "csv"),
        (".xy (TOPAS-compatible)", "xy_topas"),
    ]
    export_dropdown = Dropdown(
        label="Export as", button_type="primary", menu=dropdown_menu, width_policy="min"
    )

    dropdown_callback = CustomJS(
        args=dict(source=source),
        code="""
        if (cb_obj.item == "csv") {
            """
        + GENERATE_CSV_CALLBACK
        + """
        } else if (cb_obj.item == "xy_topas") {
            """
        + GENERATE_XY_CALLBACK
        + """
        }
        """,
    )
    export_dropdown.js_on_click(dropdown_callback)
    return export_dropdown


"""Additional style suitable for grid plots"""
grid_style = {
    "attrs": {
        # apply defaults to Figure properties
        "Figure": {
            "toolbar_location": "above",
            "outline_line_color": None,
            "min_border_right": 10,
        },
        "Title": {
            "text_font_style": "bold",
            "text_font": TYPEFACE,
        },
        # apply defaults to Axis properties
        "Axis": {
            "axis_label_text_font": TYPEFACE,
            "axis_label_text_font_style": "normal",
            "major_tick_in": 0,
            "minor_tick_out": 0,
            "minor_tick_in": 0,
            "axis_line_color": None,
            "major_tick_line_color": None,
            "minor_tick_line_color": None,
        },
        "Grid": {
            "grid_line_color": None,
        },
        # apply defaults to Legend properties
        "Legend": {
            "background_fill_alpha": 0.8,
        },
    }
}


DATALAB_BOKEH_THEME = Theme(json=style)
DATALAB_BOKEH_GRID_THEME = Theme(json=grid_style)


def selectable_axes_plot(
    df: dict[str, pd.DataFrame] | list[pd.DataFrame] | pd.DataFrame,
    x_options: list[str] | None = None,
    y_options: list[str] | None = None,
    color_options: list[str] | None = None,
    color_mapper: ColorMapper | None = None,
    series_color_values: list[float] | None = None,
    series_color_label: str | None = None,
    x_default: str | None = None,
    y_default: str | list[str] | None = None,
    label_x: bool = True,
    label_y: bool = True,
    plot_points: bool = True,
    point_size: int = 4,
    plot_line: bool = True,
    plot_title: str | None = None,
    plot_index: int | None = None,
    tools: list | None = None,
    show_table: bool = False,
    use_unique_labels: bool = True,
    parameters: dict | None = None,
    scale_y_on_wheel: bool = False,
    **kwargs,
):
    """
    Creates a Bokeh layout with selectable axes and one of three coloring modes:

    - Mode A (default): each series gets a fixed color from the Dark2 palette, cycled by index.
      Use this when df is a list or dict of DataFrames representing distinct datasets (e.g. files).
      A labeled legend is shown on the right when there is more than one series.

    - Mode B (color_options): each *point* within a single DataFrame is colored by the value of a
      numeric column, via a ColorMapper. Use this for data where a continuous quantity varies
      per-point (e.g. EIS colored by frequency). Produces a colorbar. In practice this mode is
      only used with a single DataFrame so the legend is never shown, but it is not explicitly
      suppressed if multiple series are passed.

    - Mode C (series_color_values): each *series* gets a single color sampled from Viridis256
      based on a numeric value associated with that series as a whole (e.g. cycle number,
      temperature). Use this when multiple DataFrames should be colored on a continuous scale
      rather than the discrete Dark2 palette. Produces a colorbar; no legend.

    Args:
        df: Dataframe, or list/dict of dataframes from data block.
        x_options: Selectable fields to use for the x-values.
        y_options: Selectable fields to use for the y-values.
        color_options: (Mode B) List of column names for point coloring; the first entry is used
            to color each point via a ColorMapper.
        color_mapper: (Mode B) ColorMapper instance; defaults to LinearColorMapper(Cividis256).
        series_color_values: (Mode C) Numeric value per series; length must match number of series.
        series_color_label: (Mode C) Label for the colorbar.
        x_default: Default x-axis that is plotted at start, defaults to first value of `x_options`.
        y_default: Default y-axis that is plotted at start, defaults to first value of `y_options`.
            If provided a list, the first entry will be plotted as solid line, and all others will
            be transparent lines.
        plot_points: Whether to use plot markers.
        point_size: The size of markers, if enabled.
        plot_line: Whether to draw a line between points.
        plot_title: Global plot title to give to the figure.
        plot_index: If part of a larger number of plots, use this index for e.g., choosing the correct
            value in the colour cycle.
        tools: A list of Bokeh tools to enable.
        show_table: Whether to render the data as a table above the plot.
        use_unique_labels: Whether to shorten labels via generate_unique_labels. Set to False
            when dict keys are already clean human-readable labels (e.g. "Cycle 0") and should
            be used verbatim. Defaults to True for backwards compatibility with filename-based labels.

    Returns:
        Bokeh layout
    """

    # Establish the 'first' dataframe to generate plot settings
    if not isinstance(df, pd.DataFrame):
        if isinstance(df, dict):
            _df = df[next(iter(df))]
        elif isinstance(df, list):
            _df = df[0]
    else:
        _df = df

    numeric_columns = _df.select_dtypes(include="number").columns.to_list()
    all_columns = _df.columns.to_list()

    # Only make the plot if there's more than 1 numeric column to plot
    skip_plot = False
    if x_options is None or y_options is None:
        if len(numeric_columns) < 2:
            warnings.warn(f"Only {numeric_columns} numeric columns found in data, unable to plot.")
            skip_plot = True
            if not show_table:
                return None

    if x_options is None:
        x_options = numeric_columns

    if y_options is None:
        y_options = numeric_columns

    if not x_default:
        x_default = x_options[0]

    if not y_default:
        if len(y_options) > 1:
            y_default = y_options[1]
        else:
            y_default = y_options[0]

    if isinstance(y_default, list):
        y_label = y_options[0]
    else:
        y_label = y_default

    x_axis_label = x_default if label_x else ""
    y_axis_label = y_label if label_y else ""

    p = figure(
        sizing_mode="scale_width",
        aspect_ratio=kwargs.pop("aspect_ratio", 2),
        x_axis_label=x_axis_label,
        y_axis_label=y_axis_label,
        tools=TOOLS,
        title=plot_title,
        **kwargs,
    )

    p.toolbar.logo = "grey"
    p.xaxis.ticker.desired_num_ticks = 5
    p.yaxis.ticker.desired_num_ticks = 5

    if tools:
        if isinstance(tools, list):
            p.add_tools(*tools)
        else:
            p.add_tools(tools)

    if isinstance(df, pd.DataFrame):
        df = [df]

    if series_color_values is not None and color_options:
        raise ValueError(
            "color_options (Mode B) and series_color_values (Mode C) are mutually exclusive"
        )

    if series_color_values is not None:
        n_series = len(df)
        if len(series_color_values) != n_series:
            raise ValueError(
                f"series_color_values has {len(series_color_values)} entries but df has {n_series} series"
            )
        if n_series == 0:
            raise ValueError("series_color_values is set but df contains no series")

    callbacks_x = []
    callbacks_y = []
    plot_sources = []
    source = ColumnDataSource(_df)

    # Mode B setup: ensure a mapper exists for per-point coloring
    if color_options:
        if color_mapper is None:
            color_mapper = LinearColorMapper(palette=Cividis256)

    # Mode C: sample one color per series from Viridis256 based on numeric values
    series_colors: list[str] | None = None
    series_colorbar: ColorBar | None = None
    if series_color_values is not None:
        lo, hi = min(series_color_values), max(series_color_values)
        span = hi - lo if hi != lo else 1
        series_colors = [Viridis256[int((v - lo) / span * 255)] for v in series_color_values]
        _series_mapper = LinearColorMapper(palette=Viridis256, low=lo, high=hi)
        series_colorbar = ColorBar(color_mapper=_series_mapper, title=series_color_label or "")

    hatch_patterns = [None, ".", "/", "x"]

    labels = []

    if isinstance(df, dict):
        labels = list(df.keys())

    original_labels_list = []

    for ind, df_ in enumerate(df):
        if isinstance(df, dict):
            df_temp = df[df_]
        else:
            df_temp = df_

        if labels:
            orig = str(labels[ind])
        else:
            if hasattr(df_temp, "attrs") and "original_filename" in df_temp.attrs:
                orig = df_temp.attrs["original_filename"] if len(df) > 1 else ""
            else:
                orig = df_temp.index.name if len(df) > 1 else ""

        original_labels_list.append(orig)

    legend_labels = original_labels_list
    if len(df) > 1 and use_unique_labels:
        try:
            legend_labels = generate_unique_labels(original_labels_list)
        except Exception:
            legend_labels = original_labels_list

    plot_columns = []

    for ind, df_ in enumerate(df):
        if skip_plot:
            continue

        if isinstance(df, dict):
            df_ = df[df_]

        label = legend_labels[ind] if legend_labels else ""

        if hasattr(df_, "attrs"):
            for attr in ["item_id", "original_filename", "wavelength"]:
                if attr in df_.attrs:
                    df_[attr] = df_.attrs[attr]

        source = ColumnDataSource(df_)
        plot_sources.append(source)

        if series_colors is not None:
            # Mode C: fixed color per series sampled from Viridis256 by numeric value
            line_color = series_colors[ind]
            point_color: str | dict = line_color
            point_fill_color: str | dict | None = line_color
        elif color_options:
            # Mode B: per-point color driven by a data column via ColorMapper.
            # Lines cannot use a per-point transform so fall back to black.
            line_color = "black"
            point_color = {"field": color_options[0], "transform": color_mapper}
            point_fill_color = None
            if hatch_patterns[ind % len(hatch_patterns)] is None:
                point_fill_color = point_color
        else:
            # Mode A: fixed color per series from the Dark2 palette, cycled by index
            line_color = COLORS[(plot_index if plot_index is not None else ind) % len(COLORS)]
            point_color = line_color
            point_fill_color = line_color

        # If y_default is a list, plot the first one as a solid line, and the rest as transparent "auxiliary" lines
        y_aux = None
        if isinstance(y_default, list):
            if len(y_default) > 1:
                y_aux = y_default[1:]
            y_default = y_default[0]

        circles = (
            p.circle(
                x=x_default,
                y=y_default,
                source=source,
                size=point_size,
                # Here line color is the line around the circle, so making them the same color
                line_color=point_color,
                fill_color=point_fill_color,
                hatch_pattern=hatch_patterns[ind % len(hatch_patterns)],
                hatch_color=point_color,
            )
            if plot_points
            else None
        )

        lines = (
            p.line(
                x=x_default,
                y=y_default,
                source=source,
                color=line_color,
                line_width=2,
                **{"legend_label": label} if series_colors is None else {},
            )
            if plot_line  # Modes A and C
            else None  # Mode B
        )

        if y_aux:
            for y in y_aux:
                aux_lines = (  # noqa
                    p.line(
                        x=x_default,
                        y=y,
                        source=source,
                        color=line_color,
                        alpha=0.3,
                    )
                    if plot_line
                    else None
                )

        callbacks_x.append(
            CustomJS(
                args=dict(circle1=circles, line1=lines, source=source, xaxis=p.xaxis[0]),
                code=SELECTABLE_CALLBACK_x,
            )
        )
        callbacks_y.append(
            CustomJS(
                args=dict(circle1=circles, line1=lines, source=source, yaxis=p.yaxis[0]),
                code=SELECTABLE_CALLBACK_y,
            )
        )

    if color_mapper and color_options:
        color_bar = ColorBar(color_mapper=color_mapper, title=color_options[0])  # type: ignore
        p.add_layout(color_bar, "right")

    if series_colorbar:
        p.add_layout(series_colorbar, "right")

    # Add list boxes for selecting which columns to plot on the x and y axis
    if callbacks_x:
        xaxis_select = Select(title="X axis:", value=x_default, options=x_options)
        xaxis_select.js_on_change("value", *callbacks_x)

    if callbacks_y:
        yaxis_select = Select(title="Y axis:", value=y_default, options=y_options)
        yaxis_select.js_on_change("value", *callbacks_y)

    if p.legend:
        p.legend.click_policy = "none"
        if len(df) <= 1:
            p.legend.visible = False
        else:
            legend_items = p.legend.items
            p.legend.visible = False

            from bokeh.models import Legend

            external_legend = Legend(
                items=legend_items,
                click_policy="hide",
                background_fill_alpha=0.8,
                spacing=1,
                margin=2,
            )
            p.add_layout(external_legend, "right")

    input_widgets = []
    if parameters:
        for parameter in parameters.values():
            input_widget = TextInput(title=parameter["label"], value=str(parameter["value"]))
            if parameter["event"]:
                code = parameter["event"]
                code += (
                    f"\nconsole.log('Dispatched event for', "
                    f"{json.dumps(str(parameter['label']))}, cb_obj.value)"
                )
                input_widget.js_on_change("value", *[CustomJS(code=code)])
            input_widgets.append(input_widget)

        if input_widgets:
            plot_columns.extend(input_widgets)

    if not skip_plot:
        plot_columns.append(p)
    if len(x_options) > 1:
        plot_columns.append(xaxis_select)
    if len(y_options) > 1:
        plot_columns.append(yaxis_select)

    # Only enable csv export for simple 'single dataframe' plots, for now
    if (
        source is not None
        and len(df) == 1
        and isinstance(df, list)
        and isinstance(df[0], pd.DataFrame)
    ):
        is_xrd_data = any(col in df[0].columns for col in ["2θ (°)", "intensity", "twotheta"])

        if is_xrd_data:
            export_dropdown = _get_xrd_export_dropdown(source)
            plot_columns = [export_dropdown] + plot_columns
        else:
            save_data = Button(label="Export .csv", button_type="primary", width_policy="min")
            save_data_callback = CustomJS(
                args=dict(source=source),
                code=GENERATE_CSV_CALLBACK,
            )
            save_data.js_on_click(save_data_callback)
            plot_columns = [save_data] + plot_columns

    if show_table:
        # Bokeh renders column titles as HTML, but these names come from uploaded files
        table = DataTable(
            source=source,
            columns=[TableColumn(field=c, title=html.escape(str(c))) for c in all_columns],
            editable=False,
        )
        plot_columns = [table] + plot_columns

    if plot_points and plot_line:
        from bokeh.layouts import row

        show_points_btn = Button(
            label="✓ Show points", button_type="primary", width_policy="min", margin=(2, 5, 2, 5)
        )

        circle_renderers = [r for r in p.renderers if hasattr(r.glyph, "size")]

        points_callback = CustomJS(
            args=dict(btn=show_points_btn, renderers=circle_renderers),
            code="""
                if (btn.label.includes('✓')) {
                    btn.label = '✗ Show points';
                    btn.button_type = 'default';
                    for (var i = 0; i < renderers.length; i++) {
                        renderers[i].visible = false;
                    }
                } else {
                    btn.label = '✓ Show points';
                    btn.button_type = 'primary';
                    for (var i = 0; i < renderers.length; i++) {
                        renderers[i].visible = true;
                    }
                }
            """,
        )

        show_points_btn.js_on_click(points_callback)
        controls_layout = row(show_points_btn, sizing_mode="scale_width", margin=(10, 0, 10, 0))

        plot_columns.append(controls_layout)

    if scale_y_on_wheel and plot_sources and not skip_plot:
        # Scale only the numeric y-columns (never the shared x-axis columns)
        scalable_columns = [c for c in y_options if c in numeric_columns]

        # Fix the y-range to the default trace's extent; otherwise the auto-ranging
        # would grow with the data and the peaks would appear not to scale at all
        frames = list(df.values()) if isinstance(df, dict) else df
        default_col = y_default if isinstance(y_default, str) else y_options[0]
        y_values = np.concatenate(
            [f[default_col].to_numpy() for f in frames if default_col in f.columns]
        )
        y_min = float(np.nanmin(y_values))
        y_max = float(np.nanmax(y_values))
        pad = 0.05 * ((y_max - y_min) or 1.0)
        p.y_range = Range1d(start=y_min - pad, end=y_max + pad)

        # Bokeh only fires MouseWheel events (and calls preventDefault to stop the
        # page scrolling) when a scroll tool is active. A zero-speed WheelZoomTool
        # captures the wheel without zooming itself, so the callback below is the
        # only thing that acts on the scroll.
        capture_wheel = WheelZoomTool(speed=0, description="Scroll to scale intensities")
        p.add_tools(capture_wheel)
        p.toolbar.active_scroll = capture_wheel

        # The y-axis is controlled by wheel-scaling (with a fixed range), so replace
        # the default 2D box zoom with an x-only one to avoid fighting that
        p.toolbar.tools = [t for t in p.toolbar.tools if not isinstance(t, BoxZoomTool)]
        p.add_tools(BoxZoomTool(dimensions="width"))

        scale_state = ColumnDataSource(data={"scale": [1.0], "enabled": [True]})
        p.js_on_event(
            MouseWheel,
            CustomJS(
                args=dict(sources=plot_sources, columns=scalable_columns, state=scale_state),
                code=SCALE_Y_ON_WHEEL_CALLBACK,
            ),
        )

        # A toggle (we control its state directly) to enable/disable scroll-scaling
        scale_toggle = Button(
            label="✓ Scale intensity on scroll",
            button_type="primary",
            width_policy="min",
            margin=(2, 5, 2, 5),
        )
        scale_toggle.js_on_click(
            CustomJS(
                args=dict(btn=scale_toggle, state=scale_state),
                code="""
                const enabled = !state.data['enabled'][0];
                state.data['enabled'][0] = enabled;
                btn.label = (enabled ? '✓' : '✗') + ' Scale intensity on scroll';
                btn.button_type = enabled ? 'primary' : 'default';
                """,
            )
        )
        plot_columns.append(row(scale_toggle, sizing_mode="scale_width", margin=(10, 0, 10, 0)))

    layout = column(*plot_columns, sizing_mode="scale_width")

    p.js_on_event(DoubleTap, CustomJS(args=dict(p=p), code="p.reset.emit()"))
    return layout


def double_axes_echem_plot(
    dfs: pd.DataFrame | list[pd.DataFrame],
    mode: str | None = None,
    cycle_summary_dfs: list[pd.DataFrame] | None = None,
    x_options: Sequence[str] = [],
    pick_peaks: bool = True,
    normalized: bool = False,
    plotting_mode: str | None = None,
    **kwargs,
) -> gridplot:
    """Creates a Bokeh plot for electrochemistry data.

    Args:
        dfs: A single DataFrame or list of pre-processed DataFrames, each containing
            capacities and voltages, indexed by half cycle. Single DataFrames are
            automatically converted to a list for backward compatibility.
        mode: Either "dQ/dV", "dV/dQ", "normal" or None.
        cycle_summary_dfs: Optional list of dataframes containing
            cycle summary information, to plot final capacities.
        x_options: Columns from each DataFrame in `dfs` that can be selected for the
            first plot. The first will be used as the default.
        pick_peaks: Whether or not to pick and plot the peaks in dV/dQ mode.
        normalized: Whether or not the dataframes contain data normalised by mass
        plotting_mode: Single, multi, or comparison mode to control legends and colors.

    Returns: The Bokeh layout.
    """

    if isinstance(dfs, pd.DataFrame):
        dfs = [dfs]

    if not x_options:
        x_options = (
            ["capacity (mAh/g)", "voltage (V)", "time (s)", "time (h)", "current (mA/g)"]
            if normalized
            else ["capacity (mAh)", "voltage (V)", "time (s)", "time (h)", "current (mA)"]
        )

    x_options = [opt for opt in x_options if opt in dfs[0].columns]

    common_options = {"aspect_ratio": 1.5, "tools": TOOLS}
    common_options.update(**kwargs)

    if mode == "normal":
        mode = None

    modes = ("dQ/dV", "dV/dQ", "final capacity", None)
    if mode not in modes:
        raise RuntimeError(f"Mode must be one of {modes} not {mode}.")

    # Check for if the file has only rest steps
    # Done by checking of all capacity values are zero
    # If so change the default plotting to be time against voltage
    capacity_col = "capacity (mAh/g)" if normalized else "capacity (mAh)"
    rest_only = all(
        capacity_col not in df.columns or df[capacity_col].fillna(0).eq(0).all()
        for df in dfs
        if len(df) > 0
    )
    if rest_only and mode is None and "time (s)" in x_options:
        # The default capacity-vs-voltage plot would be empty, so fall
        # back to time vs voltage instead.
        warnings.warn(
            "No charge/discharge cycles were found in this data (only rest steps), "
            "so capacity cannot be plotted. Falling back to time vs voltage.",
            UserWarning,
        )
        x_options = [
            "time (s)",
            "voltage (V)",
            *[opt for opt in x_options if opt not in ("time (s)", "voltage (V)")],
        ]
    elif rest_only and mode in ("dQ/dV", "dV/dQ", "final capacity"):
        # There is no meaningful capacity differential or cycle summary to show
        # for rest-only data, so fail clearly instead of rendering an empty or
        # degenerate plot (or, for dV/dQ, hitting an IndexError below).
        raise RuntimeError(
            f"No charge/discharge cycles were found in this data (only rest steps): cannot generate a {mode} plot."
        )

    x_default = x_options[0]
    y_default = x_options[1]

    x_options = list(x_options)

    cmap = plt.get_cmap("inferno")

    plots = []
    # normal plot
    # x_label = "Capacity (mAh/g)" if x_default == "Capacity normalized" else x_default
    x_label = x_default
    p1 = figure(x_axis_label=x_label, y_axis_label="voltage (V)", **common_options)
    p1.xaxis.ticker.desired_num_ticks = 5
    plots.append(p1)

    # the differential plot
    if mode in ("dQ/dV", "dV/dQ"):
        if mode == "dQ/dV":
            p2 = figure(
                x_axis_label=mode,
                y_axis_label="voltage (V)",
                y_range=p1.y_range,
                **common_options,
            )
            p2.xaxis.ticker.desired_num_ticks = 3
        else:
            p2 = figure(
                x_axis_label=x_default, y_axis_label=mode, x_range=p1.x_range, **common_options
            )
            p2.xaxis.ticker.desired_num_ticks = 5
        plots.append(p2)

    elif mode == "final capacity" and cycle_summary_dfs:
        # Use a palette with enough colors (e.g., Category10[10] gives 5 files × 2 colors)
        palette = Category10[10]  # 10 distinct colors

        p3 = figure(
            x_axis_label="Cycle number",
            y_axis_label="capacity (mAh/g)" if normalized else "capacity (mAh)",
            **common_options,
        )

        legend_items = []

        for i, cycle_summary in enumerate(cycle_summary_dfs):
            charge_color = palette[(2 * i) % len(palette)]
            discharge_color = palette[(2 * i + 1) % len(palette)]

            # Plot charge line and marker
            charge_line = p3.line(
                x="full cycle",
                y="charge capacity (mAh/g)" if normalized else "charge capacity (mAh)",
                source=cycle_summary,
                line_width=2,
                color=charge_color,
                visible=True,
            )
            charge_marker = p3.circle(
                x="full cycle",
                y="charge capacity (mAh/g)" if normalized else "charge capacity (mAh)",
                source=cycle_summary,
                fill_color="white",
                hatch_color=charge_color,
                line_width=2,
                size=12,
                color=charge_color,
                visible=True,
            )

            # Plot discharge line and marker
            discharge_line = p3.line(
                x="full cycle",
                y="discharge capacity (mAh/g)" if normalized else "discharge capacity (mAh)",
                source=cycle_summary,
                line_width=2,
                color=discharge_color,
                visible=True,
            )
            discharge_marker = p3.triangle(
                x="full cycle",
                y="discharge capacity (mAh/g)" if normalized else "discharge capacity (mAh)",
                source=cycle_summary,
                fill_color="white",
                hatch_color=discharge_color,
                line_width=2,
                size=12,
                color=discharge_color,
                visible=True,
            )

            file_label = (
                cycle_summary["filename"].iloc[0]
                if "filename" in cycle_summary
                else f"File {i + 1}"
                if len(cycle_summary_dfs) > 1
                else "File"
            )
            # Truncate long filenames for legend display
            if len(file_label) > 40:
                file_label = file_label[:37] + "..."

            legend_items.append(
                LegendItem(
                    label=file_label,
                    renderers=[charge_marker, discharge_marker, charge_line, discharge_line],
                    index=0,  # show both markers
                )
            )

        # Add the custom legend to the plot only in comparison mode
        if plotting_mode == "comparison" and len(cycle_summary_dfs) > 1:
            custom_legend = Legend(items=legend_items)
            p3.add_layout(custom_legend)
            p3.legend.click_policy = "hide"
        p3.y_range.start = 0
        p3.xaxis.ticker.desired_num_ticks = 5

        hover_renderers = []

        for i, cycle_summary in enumerate(cycle_summary_dfs):
            # Choose the correct columns
            charge_col = "charge capacity (mAh/g)" if normalized else "charge capacity (mAh)"
            discharge_col = (
                "discharge capacity (mAh/g)" if normalized else "discharge capacity (mAh)"
            )

            # Make sure filename column exists
            if "filename" not in cycle_summary:
                cycle_summary = cycle_summary.copy()
                cycle_summary["filename"] = f"File {i + 1}"

            # Create a source for hover
            hover_source = ColumnDataSource(
                {
                    "full cycle": cycle_summary.reset_index()["full cycle"],
                    "filename": cycle_summary["filename"],
                    "charge": cycle_summary[charge_col],
                    "discharge": cycle_summary[discharge_col],
                }
            )

            hover_line = p3.line(
                x="full cycle",
                y="charge",
                source=hover_source,
                alpha=0,  # invisible
                muted_alpha=0,
                color="black",
            )
            hover_renderers.append(hover_line)

        unit = "mAh/g" if normalized else "mAh"

        hovertool = HoverTool(
            renderers=hover_renderers,
            tooltips=[
                ("Filename", "@filename"),
                ("Cycle No.", "@{full cycle}"),
                (f"Charge capacity ({unit})", "@charge{0.00}"),
                (f"Discharge capacity ({unit})", "@discharge{0.00}"),
            ],
            mode="vline",
        )
        p3.add_tools(hovertool)

    lines = []

    # Unique colormaps for each file in comparison mode
    file_cmaps = [
        plt.get_cmap("inferno"),
        plt.get_cmap("viridis"),
        plt.get_cmap("plasma"),
        plt.get_cmap("magma"),
        plt.get_cmap("cividis"),
        plt.get_cmap("cubehelix"),
        plt.get_cmap("twilight"),
        plt.get_cmap("cool"),
        plt.get_cmap("hot"),
        plt.get_cmap("spring"),
    ]

    capacity_x_options = {"capacity (mAh/g)", "capacity (mAh)"}

    for file_idx, df in enumerate(dfs):
        has_state = "state" in df.columns
        grouped_by_half_cycle = df.groupby("half cycle")

        # Pick a unique colormap for this file
        file_cmap = file_cmaps[file_idx % len(file_cmaps)]

        for ind, plot in enumerate(plots):
            x = x_default
            y = "voltage (V)"
            if ind == 1:
                if mode == "dQ/dV":
                    x = "dQ/dV (mA/V)"
                else:
                    y = "dV/dQ (V/mA)"

            # if filtering has removed all cycles, skip making the plot
            if len(df) < 1:
                raise RuntimeError("No data remaining to plot after filtering.")

            color_space = np.linspace(0.3, 0.7, max(int(df["half cycle"].max()), 1))

            for _, group in grouped_by_half_cycle:
                # Always color by half cycle, but use a different colormap for each file in comparison mode
                if plotting_mode == "comparison":
                    # If in comparison mode use a unique colormap for each file (will loop if >10 files)
                    color_idx = int(group["half cycle"].max()) - 1
                    line_color = matplotlib.colors.rgb2hex(file_cmap(color_space[color_idx]))
                else:
                    # Otherwise use the default colormap
                    color_idx = int(group["half cycle"].max()) - 1
                    line_color = matplotlib.colors.rgb2hex(cmap(color_space[color_idx]))

                # Copy to avoid SettingWithCopyWarning when NaN-masking rest steps in capacity columns
                group = group.copy()
                if has_state:
                    is_rest = group["state"] == "R"
                    for cap_col in capacity_x_options:
                        if cap_col in group.columns:
                            group[cap_col] = group[cap_col].astype(float)
                            group.loc[is_rest, cap_col] = np.nan

                line = plot.line(
                    x=x,
                    y=y,
                    source=group,
                    line_color=line_color,
                    hover_line_width=2,
                    selection_line_width=2,
                    selection_line_color="black",
                )
                if ind == 0:
                    lines.append(line)

                if mode == "dV/dQ" and ind == 1 and pick_peaks:
                    # Check if half cycle or not
                    dvdq_array = np.array(group[y])
                    if group[y].mean() < 0:
                        dvdq_array *= -1

                    peaks, _ = find_peaks(dvdq_array, prominence=5)
                    peak_locs = group.iloc[peaks]
                    p2.circle(x=x, y=y, source=peak_locs)

    # Only add the selectable axis to dQ/dV mode
    if mode in ("dQ/dV", None):
        callback_x = CustomJS(
            args=dict(lines=lines, xaxis=p1.xaxis[0]),
            code="""
                var column = cb_obj.value;
                console.log(column)
                for (let line of lines) {
                    line.glyph.x = { field: column };
                }
                xaxis.axis_label = column;
            """,
        )

        xaxis_select = Select(title="X axis:", value=x_default, options=x_options)
        xaxis_select.js_on_change("value", callback_x)

    if mode is None:
        callback_y = CustomJS(
            args=dict(lines=lines, yaxis=p1.yaxis[0]),
            code="""
                var column = cb_obj.value;
                console.log(column)
                for (let line of lines) {
                    line.glyph.y = { field: column };
                }
                yaxis.axis_label = column;
            """,
        )

        yaxis_select = Select(title="Y axis:", value=y_default, options=x_options)
        yaxis_select.js_on_change("value", callback_y)

    if plotting_mode == "comparison":
        hovertooltips = [
            ("Filename", "@{filename}"),
            ("Cycle No.", "@{full cycle}"),
            ("Half-cycle", "@{half cycle}"),
        ]
    else:
        hovertooltips = [
            ("Cycle No.", "@{full cycle}"),
            ("Half-cycle", "@{half cycle}"),
        ]

    if mode:
        crosshair = CrosshairTool(dimensions="width" if mode == "dQ/dV" else "height")
    for p in plots:
        if len(lines) < 100:
            p.add_tools(HoverTool(tooltips=hovertooltips))
        if mode:
            p.add_tools(crosshair)
        p.js_on_event(DoubleTap, CustomJS(args=dict(p=p), code="p.reset.emit()"))

    if mode == "dQ/dV":
        save_data = Button(label="Download .csv", button_type="primary", width_policy="min")
        save_data_callback = CustomJS(
            args=dict(source=ColumnDataSource(dfs[0])),
            code=GENERATE_CSV_CALLBACK,
        )
        save_data.js_on_click(save_data_callback)
        grid = [[save_data], [p1, p2], [xaxis_select]]

    elif mode == "dV/dQ":
        save_data = Button(label="Download .csv", button_type="primary", width_policy="min")
        save_data_callback = CustomJS(
            args=dict(source=ColumnDataSource(dfs[0])),
            code=GENERATE_CSV_CALLBACK,
        )
        save_data.js_on_click(save_data_callback)
        grid = [[save_data], [p1], [p2]]

    elif mode == "final capacity":
        if cycle_summary_dfs:
            save_data = Button(label="Download .csv", button_type="primary", width_policy="min")
            save_data_callback = CustomJS(
                args=dict(source=ColumnDataSource(cycle_summary_dfs[0])),
                code=GENERATE_CSV_CALLBACK,
            )
            save_data.js_on_click(save_data_callback)
            grid = [[save_data], [p3]]
        else:
            warnings.warn("Unable to generate cycle summary plot for this dataset.")
            return None
    else:
        grid = [[p1], [xaxis_select], [yaxis_select]]

    return gridplot(grid, sizing_mode="scale_width", toolbar_location="below")
