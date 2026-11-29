# General workspace

## Assumption

This workspace contained no source module when the unit tests were added, so a
minimal `main.py` was created as the main module and the tests target it. If the
real main module lives elsewhere, replace `main.py` and adapt
`tests/test_main.py` to its public API.

## Running the tests

From this directory:

```sh
python3 -m unittest discover -s tests -v
```
