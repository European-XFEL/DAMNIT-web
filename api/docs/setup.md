# Setup

## Installation

!!! todo

## Debugging

If using `VSCode`, the following `launch.json` file can be used to start the server with the built-in debugger:

```json
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "Python Debugger: Module",
            "type": "debugpy",
            "request": "launch",
            "module": "damnit_api.main"
        }
    ]
}
```

## Configuration

### Data Root

`DW_API_DATA_ROOT` sets the folder that holds the proposals, as `<instrument>/<cycle>/p<number>`. Its default is `/gpfs/exfel/exp`. When MyMdC gives a proposal folder under `/gpfs/exfel/exp`, the API looks for it at the same place under the data root. Point it at a folder of copies to open a proposal's copy in place of the real one. The folder must exist, and its path must be absolute.

The API's own database keeps the folder of each proposal it has read. Give each data root its own database file with `DW_API_DB_PATH`. Otherwise the API keeps using the folders of the previous root. With both variables set, `uv run -m damnit_api._db.bootstrap` creates the file.

### Mocked Data

Mocked data sources are implemented in some of the modules.

#### Metadata - MyMdC and DAMNIT Data Paths

If the configuration for MyMdC's API is not provided then a mock API response file will be used. By default this is the file in `./tests/mock/_mymdc.json`, feel free to update this as required or change it in place.

Alternatively, `mock_responses_file` can be provided with a path to a different file (e.g. via `DW_API_MYMDC__MOCK_RESPONSES_FILE`).

!!! important

    For convenience, this file sets `def_proposal_path` for proposal `900000` to `/tmp/gpfs/exfel/exp/HSLAB/201730/p900000/raw"`. As this field is what is used to find the proposal directory that means you can place damnit data in `/tmp/gpfs/exfel/exp/HSLAB/201730/p900000/usr/Shared/amore` and API calls will read the contents of that directory.
