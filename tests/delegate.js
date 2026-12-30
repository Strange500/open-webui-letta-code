class DeterministicPongExecutor {
  async execute({body, history}) {
    const input = JSON.stringify(body.messages);
    const say = text => createAssistantMessageStream({content:[{type:"text", text}]});
    const webCall = (id, name, args) => createStream([
      {message_type:"approval_request_message",tool_call:{
        tool_call_id:id,name,arguments:JSON.stringify(args)}},
      {message_type:"stop_reason",stop_reason:"requires_approval"}
    ]);
    if (input.includes("fixture-patch-result")) return say("tested offline");
    if (input.includes("fixture-dev")) {
      if (!body.client_tools.some(t => t.name === "TestPatch")) return say("missing");
      return webCall("call-dev", "TestPatch", {path:"demo.py", old:"x", new:"y"});
    }
    if (input.includes("verified-blob")) return say("read file");
    if (input.includes("fixture-github")) {
      if (!body.client_tools.some(t => t.name === "GitHubRead")) return say("missing");
      return webCall("call-github", "GitHubRead", {
        repo:"example/project", action:"file", target:"main:demo.py", page:1
      });
    }
    if (input.includes("fixture-web")) {
      if (!["PublicSearch","PublicFetch"].every(name => body.client_tools.some(t => t.name === name)))
        return say("missing");
      return webCall("call-web", "PublicSearch", {query:"fixture-web"});
    }
    if (input.includes("page-cleaned")) return say("searched and read");
    if (input.includes("second.example.org"))
      return webCall("call-page","PublicFetch",{url:"https://second.example.org/"});
    if (input.includes("first.example.org"))
      return webCall("call-followup","PublicSearch",{query:"fixture-web"});
    if (input.includes("fixture-counters")) {
      return createStream([
        {message_type:"assistant_message",content:[{type:"text",text:"counted"}]},
        {message_type:"usage_statistics",prompt_tokens:120,completion_tokens:10,
          total_tokens:130,context_tokens:115,cached_input_tokens:20,reasoning_tokens:2},
        {message_type:"stop_reason",stop_reason:"end_turn"}
      ]);
    }
    if (input.includes("fixture-provider-error")) {
      return createStream([
        {message_type: "error_message", error_type: "llm_error",
          message: "usage_limit_reached", detail: "usage_limit_reached PRIVATE"},
        {message_type: "stop_reason", stop_reason: "error"}
      ]);
    }
    if (hasApprovalResults(body)) return say("launched");
    if (input.includes("fixture-manual")) {
      return webCall("call-manual", "Agent", {
        subagent_type:"general-purpose", description:"PRIVATE", prompt:"fixture-manual"
      });
    }
    if (input.includes("task-notification")) {
      const results = JSON.stringify(history) + input;
      return say(results.includes("worker-result-a") && results.includes("worker-result-b") && results.includes("worker-result-c")
        ? "summary" : "waiting");
    }
    if (input.includes("fixture-delegate")) {
      return createStream([
        ...["a", "b", "c"].map(id => ({
          message_type: "approval_request_message",
          tool_call: {
            tool_call_id: "call-" + id,
            name: "Agent",
            arguments: JSON.stringify({
              description: "Test child " + id,
              prompt: "fixture-worker-" + id,
              model: "gpt-6-luna-low",
              subagent_type: "general-purpose",
            })
          }
        })),
        {message_type:"stop_reason",stop_reason:"requires_approval"}
      ]);
    }
    // Check the actual child command line, not just the parent approval.
    const tools = process.argv[process.argv.indexOf("--tools") + 1].split(",");
    if (!process.argv.includes("personnel-research") ||
        !process.argv.includes("gpt-6-luna-low") ||
        !tools.includes("web_search") ||
        !body.client_tools?.some(t => t.name === "SendAgentMessage") ||
        body.client_tools.some(t => t.name !== "SendAgentMessage") ||
        tools.some(t => !["web_search", "fetch_webpage", "SendAgentMessage"].includes(t))) {
      return say("unexpected worker configuration");
    }
    await new Promise(resolve => setTimeout(resolve, 1500));
    return say("worker-result-" + input.match(/fixture-worker-([abc])/)[1]);
  }
}
