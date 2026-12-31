//@target illustrator
// Description: Prompt for a name and create a direct sublayer inside Live.
(function () {
    if (!app.documents.length) throw new Error("Open an Illustrator document first.");
    var doc = app.activeDocument;
    var live = null;
    for (var i = 0; i < doc.layers.length; i += 1) {
        if (doc.layers[i].name === "Live") { live = doc.layers[i]; break; }
    }
    if (!live) throw new Error("The document has no Live layer. Create it first with Make Layers.");
    var name = prompt("Name for the new Live sublayer:", "Sublayer", "Create Live Child");
    if (name === null) return;
    name = String(name).replace(/^\s+|\s+$/g, "");
    if (!name) throw new Error("Enter a name for the new Live sublayer.");
    var base = name, suffix = 2, exists = true;
    while (exists) {
        exists = false;
        for (var j = 0; j < live.layers.length; j += 1) {
            if (live.layers[j].name === name) { exists = true; name = base + " " + suffix++; break; }
        }
    }
    live.visible = true;
    live.locked = false;
    var child = live.layers.add();
    child.name = name;
    doc.activeLayer = child;
    return "Created Live child " + name + ".";
}());
