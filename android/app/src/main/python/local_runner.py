"""Execution bridge for Python files stored in a local project."""

import ast
import builtins
import contextlib
import io
import json
import os
import pathlib
import sys
import traceback


def _gui_input(prompt=""):
    """Route Python input() to the app's GUI input dialog."""
    from com.bulanramadhan.googlecolabmanager import LocalPythonInput

    return str(LocalPythonInput.readLine(str(prompt)))


def _run_notebook(path, namespace):
    with open(path, "r", encoding="utf-8-sig") as stream:
        notebook = json.load(stream)
    cells = notebook.get("cells")
    if not isinstance(cells, list):
        raise ValueError("Invalid notebook: missing cells array.")

    for index, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)
        if not isinstance(source, str):
            raise ValueError("Invalid source in notebook cell %s." % index)
        if not source.strip():
            continue

        print("\n[Notebook cell %s]" % index)
        tree = ast.parse(source, filename="%s [cell %s]" % (path, index))
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            final_expression = ast.Expression(tree.body.pop().value)
            if tree.body:
                exec(compile(ast.Module(body=tree.body, type_ignores=[]), path, "exec"), namespace)
            result = eval(compile(final_expression, path, "eval"), namespace)
            if result is not None:
                print(repr(result))
        else:
            exec(compile(tree, path, "exec"), namespace)


def execute_file(file_path, project_root=None):
    """Execute a .py or .ipynb file and return a JSON result."""
    output = io.StringIO()
    path = pathlib.Path(file_path).resolve()
    extension = path.suffix.lower()
    if extension not in (".py", ".ipynb"):
        return json.dumps({
            "success": False, "output": "",
            "error": "Only Python (.py) and Jupyter Notebook (.ipynb) files are supported.",
            "pythonVersion": sys.version.split()[0],
        })
    if not path.is_file():
        return json.dumps({
            "success": False, "output": "",
            "error": "The selected project file no longer exists.",
            "pythonVersion": sys.version.split()[0],
        })

    original_directory = os.getcwd()
    project_directory = str(pathlib.Path(project_root).resolve()) if project_root else str(path.parent)
    added_paths = []
    namespace = {
        "__name__": "__main__",
        "__file__": str(path),
        "__package__": None,
        "input": _gui_input,
    }
    for import_directory in (project_directory, str(path.parent)):
        if import_directory not in sys.path:
            sys.path.insert(0, import_directory)
            added_paths.append(import_directory)

    success = True
    error_text = ""
    original_input = builtins.input
    builtins.input = _gui_input
    try:
        os.chdir(project_directory)
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            if extension == ".py":
                source = path.read_text(encoding="utf-8-sig")
                exec(compile(source, str(path), "exec"), namespace)
            else:
                _run_notebook(str(path), namespace)
    except BaseException:
        success = False
        error_text = traceback.format_exc()
        output.write(error_text)
    finally:
        builtins.input = original_input
        os.chdir(original_directory)
        for import_directory in added_paths:
            try:
                sys.path.remove(import_directory)
            except ValueError:
                pass

    return json.dumps({
        "success": success, "output": output.getvalue(),
        "error": error_text, "pythonVersion": sys.version.split()[0],
    })
