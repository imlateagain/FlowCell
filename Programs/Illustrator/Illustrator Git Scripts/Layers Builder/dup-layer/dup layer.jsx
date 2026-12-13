//@target illustrator
// Description: Duplicate selected or highlighted Illustrator layers.
#include "flowcell-layer-tree-selection.jsxinc"
(function () {
  var keys = FlowCellLayersBuilderSelection.readHighlightedKeys(true);
  FLOWCELL_ARGS = { op: "duplicate", keys: keys };
  var owner = new File(typeof FLOWCELL_SCRIPT_PATH !== "undefined" ? FLOWCELL_SCRIPT_PATH : $.fileName);
  var result = $.evalFile(new File(owner.parent.fsName + "/layer-tree.jsx"));
  var parsed = eval("(" + result + ")");
  if (!parsed.ok) throw new Error(parsed.error || "Could not duplicate the layer.");
  return "Duplicated layer.";
}());
