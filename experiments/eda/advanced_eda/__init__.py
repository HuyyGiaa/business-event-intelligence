"""Phase 3.19 Advanced EDA and error analysis helpers.

Pure data-processing functions shared by the notebooks in
``experiments/notebooks/eda_error_analysis/advanced/``. Plotting stays in the notebooks except for the shared
style in :mod:`advanced_eda.viz`. Only Train and Dev are ever loaded: Test ids are read solely to assert that
no Test article enters an analysis (the baseline guard).
"""

SEED = 319
