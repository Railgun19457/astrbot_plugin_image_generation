export function shortcutDraft(row = {}) {
  return {
    aliases: [],
    target: "生图",
    enabled: true,
    description: "",
    parameters: {},
    ...row,
  };
}
