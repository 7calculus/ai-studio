"""
data_loader.py — turns uploaded CSVs into compact text profiles that agents
can actually reason over, instead of dumping raw (potentially huge) CSVs
into every prompt.
"""

import pandas as pd
import io


def load_csvs(uploaded_files) -> dict:
    """uploaded_files: list of Streamlit UploadedFile objects."""
    dfs = {}
    for f in uploaded_files:
        name = f.name.rsplit(".", 1)[0]
        f.seek(0)
        dfs[name] = pd.read_csv(io.BytesIO(f.read()))
    return dfs


def df_profile(df: pd.DataFrame, name: str, max_rows: int = 8) -> str:
    """Compact text profile an LLM can reason over — shape, columns,
    dtypes, a sample, and summary stats. This is what actually gets
    injected into agent prompts, not the raw CSV."""
    try:
        describe_block = df.describe(include="all").to_string()
    except Exception:
        describe_block = "(could not compute summary stats)"

    return f"""### Dataset: {name}
Shape: {df.shape[0]} rows, {df.shape[1]} columns
Columns: {list(df.columns)}
Dtypes: {df.dtypes.to_dict()}

Sample rows:
{df.head(max_rows).to_string()}

Summary stats:
{describe_block}
"""


def profile_all(dfs: dict) -> dict:
    """Returns {name: profile_text} for every loaded dataframe."""
    return {name: df_profile(df, name) for name, df in dfs.items()}