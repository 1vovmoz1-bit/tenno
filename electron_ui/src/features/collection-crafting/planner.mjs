import { collectionName } from './labels.mjs';

const nonnegative = value => Number.isSafeInteger(value) && value >= 0;
const positive = value => nonnegative(value) && value > 0;
const validId = id => typeof id === "string" && id.trim().length > 0;

// Bound the expanded tree as well as recursion. A small graph can unfold into millions of paths.
const MAX_NODES = 4096;
const MAX_DEPTH = 128;
class PlanLimit extends Error {}

function safeCount(value, id) {
  if (!nonnegative(value)) throw new PlanLimit(id);
  return value;
}

function costAfterBatches(total, unitCost, batches) {
  if (total === null || !nonnegative(unitCost)) return null;
  const result = total + unitCost * batches;
  return nonnegative(result) ? result : null;
}

/** Targets request additional output. Only ingredients may consume the original inventory. */
export function planCrafts(items, targets) {
  const plan = { roots: [], missing: [], credits: 0, seconds: 0, issues: [] };
  const catalog = items instanceof Map ? items : new Map();
  const stock = new Map();
  const surplus = new Map();
  const leaves = new Map();
  const path = new Set();
  const issueKeys = new Set();
  let nodeCount = 0;
  let unresolvedRecipes = 0;

  function issue(id, code, name) {
    const key = code + "/" + id;
    if (!issueKeys.has(key)) {
      issueKeys.add(key);
      plan.issues.push(name ? { id, code, name } : { id, code });
    }
  }

  function unknownCosts() {
    plan.credits = null;
    plan.seconds = null;
  }

  function leaf(node, missing) {
    node.missing = missing;
    const row = leaves.get(node.id) || { id: node.id, name: node.name, required: 0, missing: 0 };
    row.required = safeCount(row.required + node.required, node.id);
    row.missing = missing === null || row.missing === null ? null : safeCount(row.missing + missing, node.id);
    leaves.set(node.id, row);
    return node;
  }

  function unresolved(node, code, name) {
    issue(node.id, code, name);
    unresolvedRecipes++;
    unknownCosts();
    node.batches = null;
    return leaf(node, null);
  }

  function expand(id, required, isTarget, ingredient) {
    if (++nodeCount > MAX_NODES || path.size > MAX_DEPTH) throw new PlanLimit(id);
    const item = catalog.get(id);
    const node = { id, name: collectionName(item, ingredient), required, used: 0, batches: 0, missing: 0, children: [] };
    if (!item) {
      node.used = null;
      return unresolved(node, "unknown-item", ingredient && node.name);
    }

    // Spend original ingredient stock first. Excess output can also satisfy a later target.
    const available = stock.has(id) ? stock.get(id) : item.quantity;
    if (!isTarget && nonnegative(available)) {
      node.used = Math.min(required, available);
      stock.set(id, available - node.used);
    }
    const extra = surplus.get(id) || 0;
    const usedExtra = Math.min(required - node.used, extra);
    node.used += usedExtra;
    surplus.set(id, extra - usedExtra);
    const remaining = required - node.used;
    if (!remaining) return item.recipe || isTarget ? node : leaf(node, 0);

    if (!isTarget && !nonnegative(available)) {
      node.used = null;
      if (item.recipe) return unresolved(node, "unknown-stock");
      issue(id, "unknown-stock");
      return leaf(node, null);
    }
    if (item.recipe == null) {
      if (isTarget) {
        issue(id, "missing-recipe");
        node.batches = null;
        unknownCosts();
      }
      return leaf(node, remaining);
    }
    if (path.has(id)) return unresolved(node, "cycle");
    const { ingredients, output = 1, credits, seconds } = item.recipe;
    if (!positive(output) || !Array.isArray(ingredients) ||
        !ingredients.every(part => validId(part?.id) && positive(part.quantity))) {
      return unresolved(node, "invalid-recipe");
    }

    node.batches = Math.ceil(remaining / output);
    const produced = safeCount(node.batches * output, id);
    plan.credits = costAfterBatches(plan.credits, credits, node.batches);
    plan.seconds = costAfterBatches(plan.seconds, seconds, node.batches);
    const unresolvedBefore = unresolvedRecipes;
    path.add(id);
    for (const part of ingredients) {
      node.children.push(expand(part.id, safeCount(part.quantity * node.batches, part.id), false, part));
    }
    path.delete(id);
    if (unresolvedRecipes === unresolvedBefore) {
      surplus.set(id, safeCount((surplus.get(id) || 0) + (produced - remaining), id));
    }
    return node;
  }

  if ((!Array.isArray(items) && !(items instanceof Map)) || !Array.isArray(targets)) {
    issue("", "invalid-input");
    unknownCosts();
    return plan;
  }
  if (Array.isArray(items)) for (const item of items) {
    if (!validId(item?.id)) continue;
    catalog.set(item.id, item);
  }
  try {
    for (const target of targets) {
      if (!validId(target?.id) || !positive(target.quantity)) {
        issue(validId(target?.id) ? target.id : "", "invalid-quantity");
        unknownCosts();
        continue;
      }
      plan.roots.push(expand(target.id, target.quantity, true));
    }
  } catch (error) {
    if (!(error instanceof PlanLimit)) throw error;
    return { roots: [], missing: [], credits: null, seconds: null, issues: [{ id: error.message, code: "limit" }] };
  }
  plan.missing = [...leaves.values()].filter(row => row.missing !== 0);
  return plan;
}
