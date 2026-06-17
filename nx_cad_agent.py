"""
Agentic AI solution for updating CAD parameters in Siemens NX using NX Open Python API.

This script orchestrates Claude (claude-opus-4-8) to:
1. Create a new revision of an NX part file
2. Identify a specific feature in the model tree
3. Modify an expression/parameter controlling a dimension
4. Update and regenerate the model
5. Validate downstream dependencies

Usage:
    python nx_cad_agent.py

Prerequisites:
    - Siemens NX installed with NXOpen Python bindings on sys.path
    - PYTHONPATH includes NX Open libraries (e.g., C:/Program Files/Siemens/NX/NXBIN)
    - pip install anthropic
"""

import os
import sys
import json
import shutil
import anthropic

# ---------------------------------------------------------------------------
# NX Open import guard
# ---------------------------------------------------------------------------
try:
    import NXOpen
    import NXOpen.Features
    import NXOpen.Expressions
    NX_AVAILABLE = True
except ImportError:
    NX_AVAILABLE = False
    print("[WARNING] NXOpen not found on sys.path — running in simulation mode.")

# ---------------------------------------------------------------------------
# Source / destination file paths
# ---------------------------------------------------------------------------
SRC_PART = (
    r"C:\Users\z003w5rn\OneDrive - Siemens Healthineers"
    r"\Desktop\AI Hackathon\SH0024707208_00001.prt"
)
DST_PART = (
    r"C:\Users\z003w5rn\OneDrive - Siemens Healthineers"
    r"\Desktop\AI Hackathon\SH0024707208_00002.prt"
)
TARGET_FEATURE = "15 Drill Size Hole"
PARAM_OLD_VALUE = 15.00
PARAM_NEW_VALUE = 15.50

# ---------------------------------------------------------------------------
# Simulation state (used when NX is not available)
# ---------------------------------------------------------------------------
_sim_state: dict = {
    "file_created": False,
    "part_open": False,
    "expressions": {
        "Hole_Diameter": 15.00,
        "Drill_Depth": 30.00,
    },
    "features": [
        {"name": "15 Drill Size Hole", "type": "Hole", "expression": "Hole_Diameter"},
        {"name": "Chamfer(1)",         "type": "Chamfer", "expression": None},
        {"name": "Fillet(1)",          "type": "Fillet",  "expression": None},
    ],
    "model_up_to_date": True,
    "validation_errors": [],
}


# ---------------------------------------------------------------------------
# NX Open helper functions
# ---------------------------------------------------------------------------

def _get_nx_session():
    """Return the active NX session or raise."""
    if not NX_AVAILABLE:
        raise RuntimeError("NXOpen not available.")
    return NXOpen.Session.GetSession()


def _open_part(path: str) -> "NXOpen.Part":
    session = _get_nx_session()
    base_part, load_status = session.Parts.OpenActiveDisplay(
        path, NXOpen.DisplayPartOption.AllowAdditional
    )
    if load_status.NumberUnloadedParts > 0:
        raise RuntimeError(f"Failed to load part: {path}")
    return base_part


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def create_new_revision(src_path: str, dst_path: str) -> dict:
    """Copy src_path to dst_path to create a new file revision."""
    if not os.path.exists(src_path):
        return {"success": False, "error": f"Source file not found: {src_path}"}

    try:
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        shutil.copy2(src_path, dst_path)
        if not NX_AVAILABLE:
            _sim_state["file_created"] = True
        return {"success": True, "dst_path": dst_path, "message": f"Revision created: {dst_path}"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def open_part_file(path: str) -> dict:
    """Open an NX part file in the active session."""
    if not NX_AVAILABLE:
        if not _sim_state["file_created"] and path == DST_PART:
            return {"success": False, "error": "Destination file not yet created."}
        _sim_state["part_open"] = True
        return {"success": True, "part": path, "message": f"Part opened (sim): {path}"}

    try:
        part = _open_part(path)
        return {"success": True, "part": part.FullPath, "message": f"Part opened: {path}"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def list_features(feature_filter: str = "") -> dict:
    """List features in the current part's model tree, optionally filtered by name substring."""
    if not NX_AVAILABLE:
        features = _sim_state["features"]
        if feature_filter:
            features = [f for f in features if feature_filter.lower() in f["name"].lower()]
        return {"success": True, "features": features, "count": len(features)}

    try:
        session = _get_nx_session()
        part = session.Parts.Work
        feature_list = []
        for feat in part.Features:
            name = feat.GetFeatureName()
            ftype = feat.FeatureType
            if feature_filter.lower() in name.lower():
                feature_list.append({"name": name, "type": ftype})
        return {"success": True, "features": feature_list, "count": len(feature_list)}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def get_feature_expressions(feature_name: str) -> dict:
    """Return expressions/parameters associated with a named feature."""
    if not NX_AVAILABLE:
        feat = next((f for f in _sim_state["features"] if f["name"] == feature_name), None)
        if not feat:
            return {"success": False, "error": f"Feature '{feature_name}' not found."}
        expr_name = feat.get("expression")
        if not expr_name:
            return {"success": True, "feature": feature_name, "expressions": []}
        value = _sim_state["expressions"].get(expr_name, 0.0)
        return {
            "success": True,
            "feature": feature_name,
            "expressions": [{"name": expr_name, "value": value, "units": "mm"}],
        }

    try:
        session = _get_nx_session()
        part = session.Parts.Work
        feat = next(
            (f for f in part.Features if f.GetFeatureName() == feature_name), None
        )
        if feat is None:
            return {"success": False, "error": f"Feature '{feature_name}' not found."}

        expr_list = []
        for expr in part.Expressions:
            # Features expose their expressions through associated objects
            if hasattr(expr, "FeatureExpression") and expr.FeatureExpression == feat:
                expr_list.append({
                    "name": expr.Name,
                    "value": expr.Value,
                    "units": str(expr.Units),
                })
        return {"success": True, "feature": feature_name, "expressions": expr_list}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def modify_expression(expression_name: str, new_value: float) -> dict:
    """Set the value of a named expression in the current part."""
    if not NX_AVAILABLE:
        if expression_name not in _sim_state["expressions"]:
            return {"success": False, "error": f"Expression '{expression_name}' not found."}
        old_val = _sim_state["expressions"][expression_name]
        _sim_state["expressions"][expression_name] = new_value
        _sim_state["model_up_to_date"] = False
        return {
            "success": True,
            "expression": expression_name,
            "old_value": old_val,
            "new_value": new_value,
            "message": f"Expression '{expression_name}' updated: {old_val} → {new_value} mm",
        }

    try:
        session = _get_nx_session()
        part = session.Parts.Work
        expr = next(
            (e for e in part.Expressions if e.Name == expression_name), None
        )
        if expr is None:
            return {"success": False, "error": f"Expression '{expression_name}' not found."}

        old_val = expr.Value
        expr.RightHandSide = str(new_value)
        return {
            "success": True,
            "expression": expression_name,
            "old_value": old_val,
            "new_value": new_value,
            "message": f"Expression '{expression_name}' updated: {old_val} → {new_value} mm",
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def update_model() -> dict:
    """Trigger model update/regeneration in NX."""
    if not NX_AVAILABLE:
        _sim_state["model_up_to_date"] = True
        return {"success": True, "message": "Model regenerated successfully (sim)."}

    try:
        session = _get_nx_session()
        session.Parts.Work.Features.UpdateFeatures()
        return {"success": True, "message": "Model updated and regenerated."}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def save_part() -> dict:
    """Save the current work part."""
    if not NX_AVAILABLE:
        return {"success": True, "message": f"Part saved (sim): {DST_PART}"}

    try:
        session = _get_nx_session()
        part_save_status = session.Parts.Work.Save(
            NXOpen.BasePart.SaveComponents.TrueValue,
            NXOpen.BasePart.CloseAfterSave.FalseValue,
        )
        return {"success": True, "message": "Part saved."}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def validate_geometry() -> dict:
    """Check for geometry errors and downstream dependency issues."""
    if not NX_AVAILABLE:
        errors = _sim_state["validation_errors"]
        if not _sim_state["model_up_to_date"]:
            errors = ["Model has pending updates — run update_model first."]
        return {
            "success": True,
            "valid": len(errors) == 0,
            "errors": errors,
            "message": "Geometry valid — no downstream issues detected." if not errors
                       else f"{len(errors)} issue(s) found.",
        }

    try:
        session = _get_nx_session()
        part = session.Parts.Work
        checker = part.CreateGeometricAnalysis()
        checker.Check()
        error_count = checker.NumberOfErrors
        errors = [checker.GetError(i).Description for i in range(error_count)]
        return {
            "success": True,
            "valid": error_count == 0,
            "errors": errors,
            "message": "Geometry valid." if error_count == 0 else f"{error_count} error(s) found.",
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------

TOOL_MAP = {
    "create_new_revision":       lambda p: create_new_revision(p["src_path"], p["dst_path"]),
    "open_part_file":            lambda p: open_part_file(p["path"]),
    "list_features":             lambda p: list_features(p.get("filter", "")),
    "get_feature_expressions":   lambda p: get_feature_expressions(p["feature_name"]),
    "modify_expression":         lambda p: modify_expression(p["expression_name"], p["new_value"]),
    "update_model":              lambda p: update_model(),
    "save_part":                 lambda p: save_part(),
    "validate_geometry":         lambda p: validate_geometry(),
}


def dispatch_tool(name: str, input_params: dict) -> str:
    fn = TOOL_MAP.get(name)
    if fn is None:
        return json.dumps({"success": False, "error": f"Unknown tool: {name}"})
    try:
        result = fn(input_params)
        return json.dumps(result)
    except Exception as exc:
        return json.dumps({"success": False, "error": str(exc)})


# ---------------------------------------------------------------------------
# Claude tool schemas
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "create_new_revision",
        "description": (
            "Copy an NX part file to create a new revision. "
            "Must be called before opening the destination file."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "src_path": {"type": "string", "description": "Absolute path to the source .prt file."},
                "dst_path": {"type": "string", "description": "Absolute path for the new revision .prt file."},
            },
            "required": ["src_path", "dst_path"],
        },
    },
    {
        "name": "open_part_file",
        "description": "Open an NX part file in the active NX session.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path to the .prt file to open."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "list_features",
        "description": "List features in the current part's model tree. Optionally filter by name substring.",
        "input_schema": {
            "type": "object",
            "properties": {
                "filter": {"type": "string", "description": "Optional substring to filter feature names."},
            },
            "required": [],
        },
    },
    {
        "name": "get_feature_expressions",
        "description": "Retrieve all expressions/parameters associated with a named feature.",
        "input_schema": {
            "type": "object",
            "properties": {
                "feature_name": {"type": "string", "description": "Exact name of the feature in the model tree."},
            },
            "required": ["feature_name"],
        },
    },
    {
        "name": "modify_expression",
        "description": "Set a new value for a named NX expression (dimension/parameter).",
        "input_schema": {
            "type": "object",
            "properties": {
                "expression_name": {"type": "string", "description": "Name of the NX expression to modify."},
                "new_value": {"type": "number", "description": "New numeric value for the expression (in mm)."},
            },
            "required": ["expression_name", "new_value"],
        },
    },
    {
        "name": "update_model",
        "description": "Trigger NX model update/regeneration after parameter changes.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "save_part",
        "description": "Save the current work part in NX.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "validate_geometry",
        "description": (
            "Check the updated part for geometry errors and downstream "
            "dependency issues. Returns a list of errors (empty list = valid)."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]

# ---------------------------------------------------------------------------
# Agentic loop
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are an expert CAD automation engineer with deep knowledge of Siemens NX Open Python API.
You have access to tools that control a live NX session. Execute the requested CAD workflow
step-by-step, using each tool in the correct logical order.

Rules:
- Always create the revision file before opening it.
- After modifying any expression, always call update_model and then validate_geometry.
- Report every tool result clearly.
- If a tool returns an error, diagnose and handle it gracefully.
- Summarise the final outcome once all steps are complete."""

USER_TASK = f"""Perform the following CAD update workflow:

1. Create a new revision of the NX part file:
   Source:      {SRC_PART}
   Destination: {DST_PART}

2. Open the new revision file in NX.

3. Locate the feature named "{TARGET_FEATURE}" in the model tree.

4. Retrieve the expression controlling the hole diameter for that feature.

5. Change the hole diameter expression from {PARAM_OLD_VALUE} mm to {PARAM_NEW_VALUE} mm.

6. Update and regenerate the model.

7. Save the updated part.

8. Validate that downstream geometry and dependencies are still valid.

9. Report a final summary of all changes made and validation status."""


def run_agent():
    client = anthropic.Anthropic()

    messages = [{"role": "user", "content": USER_TASK}]

    print("=" * 70)
    print("NX CAD Agentic Workflow — Starting")
    print("=" * 70)

    while True:
        response = client.messages.create(
            model="claude-opus-4-8",
            max_tokens=8096,
            thinking={"type": "adaptive"},
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        # Collect assistant message content
        assistant_content = response.content
        messages.append({"role": "assistant", "content": assistant_content})

        # Print any text blocks
        for block in assistant_content:
            if block.type == "text":
                print(f"\n[Claude]\n{block.text}")
            elif block.type == "thinking":
                pass  # skip raw thinking output

        # Check stop reason
        if response.stop_reason == "end_turn":
            print("\n" + "=" * 70)
            print("Workflow complete.")
            print("=" * 70)
            break

        if response.stop_reason != "tool_use":
            print(f"\n[Agent] Unexpected stop_reason: {response.stop_reason}")
            break

        # Execute all tool calls
        tool_results = []
        for block in assistant_content:
            if block.type != "tool_use":
                continue
            tool_name = block.name
            tool_input = block.input
            print(f"\n[Tool Call] {tool_name}({json.dumps(tool_input, indent=2)})")
            result_str = dispatch_tool(tool_name, tool_input)
            result_data = json.loads(result_str)
            print(f"[Tool Result] {json.dumps(result_data, indent=2)}")
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": result_str,
            })

        messages.append({"role": "user", "content": tool_results})


if __name__ == "__main__":
    run_agent()
