// Runs only in the throwaway wheel copy. No HTTP, real credentials or payload logs.
globalThis.fetch = async () => { throw new Error("offline fixture"); };
let fixtureKey;
let fixtureTurn = 0;
let fixtureMemory;
function fixtureResponse(params, model, apiKey) {
  const turn = ++fixtureTurn;
  if (!isChatGPTSignIn(model, apiKey) || !params.prompt_cache_key ||
      (turn > 1 && turn <= 3 && fixtureKey !== params.prompt_cache_key)) throw Error("profile or affinity");
  fixtureKey = params.prompt_cache_key;

  // Size the actual serialized tool schemas and message history. Split the core
  // projection out of the system text once, without touching any memory files.
  const system = params.input[0].content;
  const parts = params.input.at(-1).content;
  const current = parts.map(p => p.text).join("");
  if (current.includes("!pdf 2,4 fixture-pdf")) {
    const pdf = JSON.parse(current.split("\n").at(-1));
    if (params.tools?.length || parts.some(p => p.type !== "input_text") ||
        current.includes("OMITTED") || pdf.total !== 4 || pdf.pages.length !== 2 ||
        pdf.pages[0].page !== 2 || pdf.pages[0].text !== "Price: 42" ||
        pdf.pages[1].page !== 4 || pdf.pages[1].text !== "Price: 86")
      throw Error("PDF page contract");
  } else if (turn > 3) {
    const images = params.input.flatMap(m => Array.isArray(m.content)
      ? m.content.filter(p => p.type === "input_image") : []);
    if (turn % 2 === 0) {
      const expected = "fixture openai/" + model.id + " ";
      const mime = current.endsWith(expected + "PNG") ? "png" :
        current.endsWith(expected + "JPEG") ? "jpeg" : null;
      if (!mime || model.provider !== "openai" || model.api !== "openai-responses" ||
          !model.input.includes("image") || params.tools?.length ||
          images.length !== 1 || images[0] !== parts.at(-1) ||
          !images[0].image_url.startsWith("data:image/" + mime + ";base64,"))
        throw Error("image contract");
    } else if (images.length || !current.endsWith("Text follow-up") || !current.includes("fixture openai/")) {
      throw Error("image replay or missing text history");
    }
  } else {
    const marker = "Reply OK";
    const external = t => ["PublicSearch", "PublicFetch", "GitHubRead"].includes(t.name);
    if (!fixtureMemory || !system.includes(fixtureMemory) || !current.endsWith(marker) ||
        params.tools.filter(external).length !== 3) throw Error("unexpected fixture layout");
    const previous = params.input.slice(1, -1);
    const sizes = {
      system: estimateSerializedTokens(system.replace(fixtureMemory, "")),
      memory: estimateSerializedTokens(fixtureMemory),
      tools: estimateSerializedTokens(params.tools.filter(t => !external(t))),
      external: estimateSerializedTokens(params.tools.filter(external)),
      history: previous.length ? estimateSerializedTokens(previous) : 0,
      reminder: estimateSerializedTokens(current.slice(0, -marker.length)),
      user: estimateSerializedTokens(marker)
    };
    __require("node:fs").appendFileSync("sizes.jsonl", JSON.stringify(sizes) + "\n");
  }
  const usage = {input_tokens: 21224, output_tokens: 5, total_tokens: 21229};
  if (turn === 2) {
    usage.input_tokens_details = {cached_tokens: 0, cache_write_tokens: 0};
    usage.output_tokens_details = {reasoning_tokens: 0};
  } else if (turn === 3) {
    usage.input_tokens_details = {cached_tokens: 16384, cache_write_tokens: 128};
    usage.output_tokens_details = {reasoning_tokens: 3};
  }
  const item = {id: "msg_" + turn, type: "message", role: "assistant",
    content: [{type: "output_text", text: "OK"}]};
  return {response: new Response(), data: [
    {type: "response.output_item.added", output_index: 0, item: {...item, content: []}},
    {type: "response.output_text.delta", output_index: 0, delta: "OK"},
    {type: "response.output_item.done", output_index: 0, item},
    {type: "response.completed", response: {id: "resp_" + turn, status: "completed", output: [item], usage}}
  ]};
}
