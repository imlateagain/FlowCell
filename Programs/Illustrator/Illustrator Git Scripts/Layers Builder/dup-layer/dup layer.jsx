//@target illustrator
// Description: Duplicate selected or highlighted Illustrator layers.
#include "flowcell-layer-tree-selection.jsxinc"
(function () {
  var selection = app.documents.length ? app.activeDocument.selection : null;
  var hasArtwork = false;
  if (selection && selection.typename) selection = [selection];
  for (var i = 0; selection && i < selection.length; i += 1) {
    var type = String(selection[i].typename || "");
    if (type !== "TextRange" && type !== "InsertionPoint") { hasArtwork = true; break; }
  }
  var keys = hasArtwork ? [] : FlowCellLayersBuilderSelection.readHighlightedKeys(true);
  FLOWCELL_ARGS = { op: "duplicate", keys: keys };
  var owner = new File(typeof FLOWCELL_SCRIPT_PATH !== "undefined" ? FLOWCELL_SCRIPT_PATH : $.fileName);
  var result = $.evalFile(new File(owner.parent.fsName + "/layer-tree.jsx"));
  var parsed = eval("(" + result + ")");
  if (!parsed.ok) throw new Error(parsed.error || "Could not duplicate the layer.");
  return "Duplicated layer.";
}());
