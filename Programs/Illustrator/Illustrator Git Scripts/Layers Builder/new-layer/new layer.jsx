//@target illustrator
// Description: Create a named top-level Illustrator layer.
(function () {
  if (!app.documents.length) throw new Error("Open an Illustrator document first.");
  var name = prompt("Layer name:", "New Layer");
  if (name === null || !String(name).replace(/^\s+|\s+$/g, "")) return "Layer creation cancelled.";
  var layer = app.activeDocument.layers.add();
  layer.name = String(name).replace(/^\s+|\s+$/g, "");
  app.activeDocument.activeLayer = layer;
  return "Created layer " + layer.name;
}());
