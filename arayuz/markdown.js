// Güvenli, küçük bir Markdown dönüştürücü. Önce tüm metin HTML olarak kaçışlanır, sonra yalnızca
// bilinen biçimler etikete çevrilir; model çıktısı sayfaya kod enjekte edemez. Akış sırasında yarım
// kalmış kod blokları da düzgün görünür.
const Markdown = (() => {
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const escape = (s) => s.replace(/[&<>"']/g, (c) => ESC[c]);

  function inline(text) {
    const codes = [];
    text = text.replace(/`([^`\n]+)`/g, (_, c) => `\u0000${codes.push(c) - 1}\u0000`);
    text = text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>');
    text = text.replace(/(^|[\s(>])(https?:\/\/[^\s<]*[^\s<.,;:!?)'"])/g, '$1<a href="$2">$2</a>');
    text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    text = text.replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>");
    text = text.replace(/(^|[^\w])_([^_\n]+)_(?!\w)/g, "$1<em>$2</em>");
    text = text.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
    return text.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
  }

  function table(rows) {
    const cells = (r) => r.replace(/^\s*\||\|\s*$/g, "").split("|").map((c) => inline(c.trim()));
    const head = cells(rows[0]);
    const body = rows.slice(2).map(cells);
    return `<div class="table-wrap"><table><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead>` +
      `<tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function render(src) {
    const lines = escape(src.replace(/\r\n?/g, "\n")).split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^\s*```(\S*)/);
      if (fence) {
        const code = [];
        i++;
        while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) code.push(lines[i++]);
        i++;
        const lang = fence[1] ? `<span class="code-lang">${fence[1]}</span>` : "";
        out.push(`<div class="code-block">${lang}<button class="copy-code" title="Kopyala">Kopyala</button>` +
          `<pre><code>${code.join("\n")}</code></pre></div>`);
        continue;
      }
      if (/^\s*$/.test(line)) { i++; continue; }
      const heading = line.match(/^(#{1,4})\s+(.*)$/);
      if (heading) { out.push(`<h${heading[1].length + 1}>${inline(heading[2])}</h${heading[1].length + 1}>`); i++; continue; }
      if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { out.push("<hr>"); i++; continue; }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
        out.push(table(rows));
        continue;
      }
      if (/^\s*&gt;\s?/.test(line)) {
        const quote = [];
        while (i < lines.length && /^\s*&gt;\s?/.test(lines[i])) quote.push(lines[i++].replace(/^\s*&gt;\s?/, ""));
        out.push(`<blockquote>${render(quote.join("\n").replace(/&gt;/g, ">").replace(/&lt;/g, "<").replace(/&amp;/g, "&"))}</blockquote>`);
        continue;
      }
      const listMatch = line.match(/^(\s*)([-*•]|\d+[.)])\s+/);
      if (listMatch) {
        const ordered = /\d/.test(listMatch[2]);
        const items = [];
        while (i < lines.length) {
          const m = lines[i].match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/);
          if (m && /\d/.test(m[2]) === ordered) { items.push(inline(m[3])); i++; }
          else if (items.length && /^\s{2,}\S/.test(lines[i])) { items[items.length - 1] += "<br>" + inline(lines[i].trim()); i++; }
          else break;
        }
        const start = ordered ? parseInt(listMatch[2], 10) : 1;
        out.push(ordered ? `<ol${start !== 1 ? ` start="${start}"` : ""}>${items.map((t) => `<li>${t}</li>`).join("")}</ol>`
          : `<ul>${items.map((t) => `<li>${t}</li>`).join("")}</ul>`);
        continue;
      }
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^\s*(```|#{1,4}\s|[-*•]\s|\d+[.)]\s|&gt;|\|)/.test(lines[i])) {
        para.push(inline(lines[i++]));
      }
      if (!para.length) para.push(inline(lines[i++]));
      out.push(`<p>${para.join("<br>")}</p>`);
    }
    return out.join("");
  }

  // Seslendirme için düz metin: kod blokları, bağlantı adresleri ve işaretler atılır.
  function toSpeech(src) {
    return src
      .replace(/```[\s\S]*?(```|$)/g, " ")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/https?:\/\/\S+/g, "")
      .replace(/\p{Extended_Pictographic}/gu, "")
      .replace(/^\s*\|.*\|\s*$/gm, "")
      .replace(/[*_#>|~]/g, "")
      .replace(/^\s*[-•]\s+/gm, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  return { render, toSpeech, escape };
})();
