import pytest

from pydatalab.blocks.common import TabularDataBlock


def test_load_raman_txt(example_data_dir):
    with pytest.warns(UserWarning):
        df = TabularDataBlock.load(example_data_dir / "raman" / "raman_example.txt")
    assert df.shape == (1011, 2)


def test_load_labspec_raman_txt(example_data_dir):
    with pytest.warns(UserWarning):
        df = TabularDataBlock.load(example_data_dir / "raman" / "labspec_raman_example.txt")
    assert df.shape == (341, 2)


def test_simple_csv(example_data_dir):
    df = TabularDataBlock.load(example_data_dir / "csv" / "simple.csv")
    assert df.shape == (2, 3)
    assert df.columns.tolist() == ["test", "test2", "test3"]


def test_simple_xlsx(example_data_dir):
    df = TabularDataBlock.load(example_data_dir / "csv" / "simple.xlsx")
    assert df.shape == (4, 4)


def test_table_headers_are_escaped(tmp_path):
    """Bokeh renders table headers as HTML, so column names from files must be escaped."""
    from bokeh.models import DataTable

    from pydatalab.bokeh_plots import selectable_axes_plot

    path = tmp_path / "headers.csv"
    path.write_text("<b>x</b>,2\u03b8 (\u00b0)\n1,2\n3,4\n")

    plot = selectable_axes_plot(TabularDataBlock.load(path), show_table=True)
    columns = plot.select_one({"type": DataTable}).columns

    assert [c.title for c in columns] == ["&lt;b&gt;x&lt;/b&gt;", "2\u03b8 (\u00b0)"]
    # The field has to match the name in the data source
    assert [c.field for c in columns] == ["<b>x</b>", "2\u03b8 (\u00b0)"]
