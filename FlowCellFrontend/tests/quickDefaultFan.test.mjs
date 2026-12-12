import assert from "node:assert/strict";
import test from "node:test";
import { createButtonStateDocument } from "./.compiled-button-system/button/state/buttonDefaults.js";
import { buildQuickDefaultFanDocument, ensureFanSetup, ensureRegularPopout } from "./.compiled-button-system/button/state/buttonDocumentOperations.js";
import { createButtonSourceIdentity } from "./.compiled-button-system/button/state/sourceIdentity.js";
import { withCanonicalPanelFanMotion } from "./.compiled-button-system/button/windows/buttonWindowThemeDocument.js";
import { expandedButtonPopoutPlacementIds } from "./.compiled-button-system/button/state/buttonPopoutInteractionOperations.js";

function fixture() {
  const document = createButtonStateDocument();
  const buttons = ["Save Blender", "save png", "obj import", "slicer", "cura", "orca", "save stl"].map((label, i) => ({
    id: `script-${i}`, role: "single-script", sourceIdentity: createButtonSourceIdentity("Blender", "Files", `${i}.py`),
    label, tooltip: "", executionTarget: { kind: "panel-script", programName: "Blender", panelName: "Files", fileName: `${i}.py` },
    defaultSkinId: "skin-default-neutral", defaultTextFitMode: "shrink", disabled: false,
    activationAnimation: null, activationBehavior: null, toolSetParentId: null, toolSetBehavior: null, metadata: {}
  }));
  buttons.forEach(button => { document.buttons[button.id] = button; });
  const args = { document, programName: "Blender", panelName: "Files", buttons };
  const old = ensureFanSetup(args);
  document.surfaces[old.fanSurfaceId].uniformButtonSize = { width: 69, height: 41 };
  for (const id of document.surfaces[old.fanSurfaceId].placementIds) {
    Object.assign(document.placements[id], { width: 69, height: 41, skinOverrideId: "skin-main-key-family-default", matchHitboxToSkin: false });
  }
  old.animation = { durationMs: 9000, staggerMs: 700, easing: "linear", spinEnabled: true };
  old.collapsedPanelOwnerBounds = { left: 100, top: 100, width: 69, height: 41 };
  const pop = ensureRegularPopout(document, buttons);
  document.placements[pop.memberPlacementIds[0]].x = 987;
  return { args, old, pop };
}

test("quick default Fan ignores matching saved setups and leaves all saved state untouched", () => {
  const { args, old, pop } = fixture();
  const before = structuredClone(args.document);
  const { document, setup } = buildQuickDefaultFanDocument(args);
  assert.notEqual(setup.id, old.id);
  assert.notEqual(setup.fanSurfaceId, old.fanSurfaceId);
  assert.deepEqual(args.document, before);
  assert.deepEqual(document.fanSetups[old.id], old);
  assert.deepEqual(document.popoutUnits[pop.id], pop);
  assert.deepEqual(document.placements[pop.memberPlacementIds[0]], before.placements[pop.memberPlacementIds[0]]);
  assert.equal(document.revision, before.revision);
  assert.equal(document.surfaces[setup.fanSurfaceId].uniformButtonSize, null);
  assert.equal(setup.collapsedPanelOwnerBounds, undefined);
  assert.deepEqual(setup.animation, { durationMs: 180, easing: "ease-out", staggerMs: 30, spinEnabled: false });
  for (const id of document.surfaces[setup.fanSurfaceId].placementIds) {
    const placement = document.placements[id];
    assert.equal(placement.skinOverrideId, "skin-default-neutral");
    assert.equal(placement.matchHitboxToSkin, true);
    assert.notEqual(placement.width, 69);
  }
  const next = buildQuickDefaultFanDocument({ ...args, document });
  assert.notEqual(next.setup.id, setup.id, "quick Fan never resolves a saved or previous temporary setup");
});

test("quick default Fan respects selected buttons and current Fan Options only", () => {
  const { args, old } = fixture();
  args.document.buttons[old.panelOwnerButtonId].metadata.panelFanMotionStyle = "spin";
  const selected = [args.buttons[2], args.buttons[0], args.buttons[2]];
  const { setup } = buildQuickDefaultFanDocument({ ...args, buttons: selected });
  assert.deepEqual(setup.fanMemberButtonIds, [args.buttons[2].id, args.buttons[0].id]);
  assert.equal(setup.animation.spinEnabled, true);
  assert.equal(setup.animation.durationMs, 180);
  assert.equal(setup.animation.staggerMs, 30);
});

test("Fan Options direction reaches an open quick draft without changing canonical or saved arrangements", () => {
  const { args, old } = fixture();
  const fresh = buildQuickDefaultFanDocument(args);
  const before = structuredClone(fresh.document);
  args.document.buttons[old.panelOwnerButtonId].metadata.panelFanDirection = "left";
  const canonicalBefore = structuredClone(args.document);
  const directed = withCanonicalPanelFanMotion(fresh.document, args.document);
  const ownerId = directed.surfaces[fresh.setup.fanSurfaceId].placementIds.find(id =>
    directed.placements[id].buttonId === fresh.setup.panelOwnerButtonId);
  const owner = directed.placements[ownerId];
  const members = fresh.setup.fanMemberPlacementIds.map(id => directed.placements[id]);
  assert.ok(members.every(member => member.x + member.width <= owner.x));
  assert.deepEqual(fresh.document, before);
  assert.deepEqual(args.document, canonicalBefore);
  assert.equal(withCanonicalPanelFanMotion(directed, args.document), directed);
  assert.deepEqual(directed.popoutUnits, before.popoutUnits, "ordinary Pop geometry is not a Fan direction target");
});

test("explicit direction translates an authored Pop fan as one group without rewriting its source", () => {
  const { args, old, pop } = fixture();
  const document = args.document;
  const originalOwner = document.surfaces[old.fanSurfaceId].placementIds.map(id => document.placements[id])
    .find(placement => placement.buttonId === old.panelOwnerButtonId);
  const owner = { ...originalOwner, id: "saved-pop-owner", surfaceId: pop.surfaceId };
  document.placements[owner.id] = owner;
  document.surfaces[pop.surfaceId].placementIds.push(owner.id);
  Object.assign(pop, { ownerPlacementId: owner.id, ownerButtonId: old.panelOwnerButtonId, interactionMode: "fan" });
  const canonical = structuredClone(document);
  canonical.buttons[old.panelOwnerButtonId].metadata.panelFanDirection = "top";
  const before = structuredClone(document);
  const directed = withCanonicalPanelFanMotion(document, canonical);
  const moved = pop.memberPlacementIds.map(id => directed.placements[id]);
  assert.ok(moved.every(member => member.y + member.height <= directed.placements[owner.id].y));
  for (const id of pop.memberPlacementIds) {
    assert.equal(directed.placements[id].x - moved[0].x, document.placements[id].x - document.placements[pop.memberPlacementIds[0]].x);
    assert.equal(directed.placements[id].width, document.placements[id].width);
  }
  assert.deepEqual(document, before);
});

function addToolSet(document, { savedOwner = false } = {}) {
  const base = document.buttons["script-0"];
  const owner = { ...structuredClone(base), id: "tool-owner", role: "tool-set-owner", label: "Rotate",
    sourceIdentity: createButtonSourceIdentity("Blender", "Files", "Rotate"), executionTarget: null };
  const children = ["X", "Y"].map((label, i) => ({ ...structuredClone(base), id: `tool-child-${i}`,
    role: "tool-set-child", label, sourceIdentity: null, executionTarget: null, toolSetParentId: owner.id }));
  [owner, ...children].forEach(button => { document.buttons[button.id] = button; });
  const template = document.placements[Object.values(document.popoutUnits)[0].memberPlacementIds[0]];
  const surface = { ...structuredClone(document.surfaces[template.surfaceId]), id: "toolset-surface",
    name: "Rotate", kind: "tool-set-popout", width: 320, height: 160, placementIds: [] };
  document.surfaces[surface.id] = surface;
  const childPlacements = children.map((child, i) => ({ ...structuredClone(template), id: `tool-child-placement-${i}`,
    buttonId: child.id, surfaceId: surface.id, x: 40 + i * 90, y: 30, width: 80, height: 40 }));
  childPlacements.forEach(placement => {
    document.placements[placement.id] = placement;
    surface.placementIds.push(placement.id);
  });
  const unit = { id: "tool", name: "Rotate", kind: "tool-set", surfaceId: surface.id, ownerButtonId: owner.id,
    childButtonIds: children.map(child => child.id), childPlacementIds: childPlacements.map(placement => placement.id),
    fields: [
      { id: "angle", kind: "number", x: 40, y: 80, width: 170, height: 28, defaultValue: 15 },
      { id: "hidden", kind: "toggle", x: 0, y: 0, width: 0, height: 0, hidden: true, defaultValue: false }
    ],
    canonicalBounds: { x: 0, y: 0, width: 320, height: 160 },
    desktopBounds: { left: 500, top: 400, width: 640, height: 320 },
    desktopBoundsFitMode: "surface", desktopBoundsEnvelope: { x: 0, y: 0, width: 320, height: 160 },
    openRule: "toggle", closeRule: "toggle", interactionMode: "pop", ownerPlacementId: null,
    transparency: 0, pinnedDefault: false, windowFitMode: "surface" };
  if (savedOwner) {
    const placement = { ...structuredClone(template), id: "saved-tool-owner", buttonId: owner.id,
      surfaceId: surface.id, x: 400, y: 300, width: 90, height: 40 };
    document.placements[placement.id] = placement;
    surface.placementIds.push(placement.id);
    unit.ownerPlacementId = placement.id;
  }
  document.popoutUnits[unit.id] = unit;
  return owner;
}

test("quick Fan deploys a selected Tool Set as a Fan that keeps its owner", () => {
  const { args } = fixture();
  const toolOwner = addToolSet(args.document);
  const before = structuredClone(args.document);
  const { document, setup } = buildQuickDefaultFanDocument({ ...args, buttons: [toolOwner] });
  assert.deepEqual(setup.selectedToolSetOwnerButtonIds, [toolOwner.id]);
  assert.deepEqual(args.document, before, "canonical state is untouched");
  const unit = document.popoutUnits.tool;
  assert.equal(unit.interactionMode, "fan");
  assert.equal(unit.openRule, "hover");
  assert.equal(unit.closeRule, "hover-out");
  assert.equal(unit.pinnedDefault, false);
  assert.equal(unit.desktopBounds, null, "saved Pop bounds never rescale the deployed Fan");
  assert.ok(unit.ownerPlacementId, "the deployed Fan has an owner placement");
  assert.ok(expandedButtonPopoutPlacementIds(document, unit).includes(unit.ownerPlacementId),
    "the owner remains visible while the Fan is deployed");
  const owner = document.placements[unit.ownerPlacementId];
  assert.equal(owner.buttonId, toolOwner.id);
  const children = unit.childPlacementIds.map(id => document.placements[id]);
  assert.ok(children.every(child => owner.x + owner.width <= child.x), "default direction opens to the right");
  assert.equal(owner.y, Math.min(...children.map(child => child.y)));
  for (const id of unit.childPlacementIds) assert.deepEqual(document.placements[id], before.placements[id]);
  assert.deepEqual(unit.fields, before.popoutUnits.tool.fields, "Tool Set fields keep their authored arrangement");
  assert.deepEqual(document.surfaces[unit.surfaceId].width, before.surfaces[unit.surfaceId].width);
});

test("quick Fan places a Tool Set owner by the Fan Options direction and reuses a saved owner", () => {
  const { args, old } = fixture();
  const toolOwner = addToolSet(args.document, { savedOwner: true });
  args.document.buttons[old.panelOwnerButtonId].metadata.panelFanDirection = "bottom";
  const { document } = buildQuickDefaultFanDocument({ ...args, buttons: [args.buttons[0], toolOwner] });
  const unit = document.popoutUnits.tool;
  assert.equal(unit.ownerPlacementId, "saved-tool-owner");
  assert.equal(document.surfaces[unit.surfaceId].placementIds.filter(id => id === "saved-tool-owner").length, 1);
  const owner = document.placements["saved-tool-owner"];
  const content = [...unit.childPlacementIds.map(id => document.placements[id]), unit.fields[0]];
  assert.ok(content.every(rect => owner.y + owner.height <= rect.y), "children deploy below the owner");
  assert.equal(owner.x, Math.min(...content.map(rect => rect.x)));
  assert.equal(owner.width, 90, "the saved owner keeps its size");
});
