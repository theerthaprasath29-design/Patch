(function () {
  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function renderInline(value) {
    return escapeHtml(value)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  }

  window.renderAssistantText = function (markdown) {
    if (window.marked && window.DOMPurify) {
      const html = window.marked.parse(String(markdown), { breaks: true, gfm: true });
      return window.DOMPurify.sanitize(html);
    }

    const lines = String(markdown).replace(/\r\n?/g, "\n").split("\n");
    const blocks = [];
    let paragraph = [];
    let listType = "";
    let listItems = [];
    let codeLines = [];
    let inCodeBlock = false;

    function flushParagraph() {
      if (paragraph.length) {
        blocks.push(`<p>${renderInline(paragraph.join(" "))}</p>`);
        paragraph = [];
      }
    }

    function flushList() {
      if (listItems.length) {
        blocks.push(`<${listType}>${listItems.map((item) => `<li>${renderInline(item)}</li>`).join("")}</${listType}>`);
        listItems = [];
        listType = "";
      }
    }

    function flushTextBlocks() {
      flushParagraph();
      flushList();
    }

    for (const line of lines) {
      if (/^\s*```/.test(line)) {
        flushTextBlocks();
        if (inCodeBlock) {
          blocks.push(`<pre><code>${codeLines.map(escapeHtml).join("\n")}</code></pre>`);
          codeLines = [];
        }
        inCodeBlock = !inCodeBlock;
        continue;
      }

      if (inCodeBlock) {
        codeLines.push(line);
        continue;
      }

      const heading = line.match(/^(#{1,3})\s+(.+)$/);
      if (heading) {
        flushTextBlocks();
        blocks.push(`<h${heading[1].length + 2}>${renderInline(heading[2])}</h${heading[1].length + 2}>`);
        continue;
      }

      const unorderedItem = line.match(/^\s*[-*]\s+(.+)$/);
      const orderedItem = line.match(/^\s*\d+[.)]\s+(.+)$/);
      if (unorderedItem || orderedItem) {
        flushParagraph();
        const nextListType = unorderedItem ? "ul" : "ol";
        if (listType && listType !== nextListType) {
          flushList();
        }
        listType = nextListType;
        listItems.push((unorderedItem || orderedItem)[1]);
        continue;
      }

      if (!line.trim()) {
        flushTextBlocks();
        continue;
      }

      flushList();
      paragraph.push(line.trim());
    }

    if (inCodeBlock) {
      blocks.push(`<pre><code>${codeLines.map(escapeHtml).join("\n")}</code></pre>`);
    }
    flushTextBlocks();
    return blocks.join("");
  };
})();
