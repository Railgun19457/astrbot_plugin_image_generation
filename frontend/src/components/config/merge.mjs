// Keep arrays ordered. Only descend into lists with stable identities.
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const object = (x) => x && typeof x === "object" && !Array.isArray(x);
const identity = {
  api_providers: (r) => r.name,
  preset_templates: (r) => r.preset_name || r.name,
  personas: (r) => r.persona_name || r.name,
};

function describe(path, v) {
  if (v === undefined) return "未设置";
  if (
    path[0] === "api_providers" ||
    /key|token|secret|password|header|proxy|url|image|credential/i.test(
      path.join("."),
    )
  )
    return "内容已隐藏";
  if (Array.isArray(v) && v.some(object))
    return (
      v.map((x) => x.preset_name || x.persona_name || x.name).join("、") ||
      "空列表"
    );
  if (object(v)) return "已配置";
  return JSON.stringify(v);
}

export function review(base, local, latest, choices = {}) {
  const rows = [];
  function visit(old, mine, live, path) {
    if (equal(mine, old) || equal(mine, live)) return live;
    if (equal(live, old)) return mine;
    const values = [old, mine, live];
    if (values.every(object)) {
      const keys = new Set(values.flatMap(Object.keys));
      return Object.fromEntries(
        [...keys]
          .map((k) => [k, visit(old[k], mine[k], live[k], [...path, k])])
          .filter(([, v]) => v !== undefined),
      );
    }
    const key = path.at(-1);
    if (values.every(Array.isArray) && Object.hasOwn(identity, key)) {
      const id = identity[key];
      const names = values.map((a) => a.map(id));
      if (
        names.every(
          (a) =>
            a.every(Boolean) &&
            a.length === new Set(a).size &&
            equal(a, names[0]),
        )
      )
        return mine.map((r, i) => visit(old[i], r, live[i], [...path, id(r)]));
    }
    const code = JSON.stringify(path);
    const [before, draft, current] = values.map((v) => describe(path, v));
    rows.push({ code, label: path.join(" / "), before, draft, current });
    return choices[code] === "mine" ? mine : live;
  }
  const result = visit(base, local, latest, []);
  return { rows, result };
}
