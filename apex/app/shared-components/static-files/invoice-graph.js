/* Interactive document graph for Knowledge Graph, document details and the assistant. */
window.InvoiceGraph = (() => {
  let sequence = 0;
  const template = document.createElement("template");
  template.innerHTML = `
<section class="inv-graph-stage" aria-label="Document graph">
  <div class="inv-graph-viewport">
    <canvas tabindex="0" aria-label="3D document graph"></canvas>
    <p class="u-VisuallyHidden" data-graph-help>Drag with the left button to pan. Drag with the right button or use arrow keys to rotate. Use the wheel or zoom buttons to change scale. Click a node to <span>pin its label or read a text fragment</span>. Press Escape to dismiss it. Use Page Up or Page Down to select a PDF.</p>
    <aside class="inv-graph-node-label" aria-label="Node information" aria-live="polite"></aside>
    <div class="inv-graph-controls" role="group" aria-label="Graph controls">
      <output data-graph-zoom aria-label="Graph zoom">100%</output>
    <button type="button" data-graph-action="zoom-in" aria-label="Zoom in" title="Zoom in">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="5"/><path d="m14 14 5 5m-9-12v6m-3-3h6"/></svg>
    </button>
    <button type="button" data-graph-action="zoom-out" aria-label="Zoom out" title="Zoom out">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="5"/><path d="m14 14 5 5m-12-9h6"/></svg>
    </button>
    <button type="button" data-graph-action="fit" aria-label="Fit graph" title="Fit graph">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M8 4H4v4m12-4h4v4M4 16v4h4m8 0h4v-4"/><path d="M9 12h6"/></svg>
    </button>
    <button type="button" data-graph-action="motion" aria-label="Pause" title="Pause" aria-pressed="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path data-graph-pause d="M9 5v14m6-14v14"/><path data-graph-play hidden d="m9 5 9 7-9 7Z"/></svg>
    </button>
    <button type="button" data-graph-action="filter" aria-label="Only documents with shared identifiers" title="Show only documents with shared identifiers" aria-pressed="false">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M10 20a1 1 0 0 0 .553.895l2 1A1 1 0 0 0 14 21v-7a2 2 0 0 1 .517-1.341L21.74 4.67A1 1 0 0 0 21 3H3a1 1 0 0 0-.742 1.67l7.225 7.989A2 2 0 0 1 10 14z" /></svg>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false" hidden><path d="M12.531 3H3a1 1 0 0 0-.742 1.67l7.225 7.989A2 2 0 0 1 10 14v6a1 1 0 0 0 .553.895l2 1A1 1 0 0 0 14 21v-7a2 2 0 0 1 .517-1.341l.427-.473" /><path d="m16.5 3.5 5 5" /><path d="m21.5 3.5-5 5" /></svg>
    </button>
    <button type="button" data-graph-action="focus" aria-label="Center selected node" title="Center selected node">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/><path d="M12 3v3m0 12v3M3 12h3m12 0h3"/></svg>
    </button>
    </div>
    <div class="inv-graph-legend" role="group" aria-label="Templates"></div>
  </div>
  <footer class="inv-graph-footer">
    <dl aria-live="polite">
      <dt>Concepts</dt><dd data-graph-nodes></dd>
      <dt>Relationships</dt><dd data-graph-links></dd>
      <dt>Updated</dt><dd data-graph-updated></dd>
      <dt>Version</dt><dd data-graph-version></dd>
    </dl>
  </footer>
</section>
  `;

  // A result decorates the authorized catalog. A saved answer cannot introduce a PDF.
  function buildScene(files, result) {
    const groups = new Map(), documents = new Map();
    function group(version, name) {
      if (!groups.has(version)) groups.set(version, {
        kind:"template", version, template:name, label:name + " · ID " + version, children:[]
      });
      return groups.get(version);
    }
    for (const file of files) {
      const root = group(file.version, file.template);
      const doc = {id:file.id, kind:"document", label:file.name, children:[], root};
      root.children.push(doc);
      documents.set(file.id, doc);
      for (const page of file.pages || []) {
        const fragments = page.fragments || [];
        doc.children.push({kind:"page", key:page.page,
          label:"Page " + page.page + " · " + page.method + " · " + fragments.length + " fragments",
          children:fragments.map(key => ({kind:"fragment", key, label:"Fragment " + key}))});
      }
    }

    function detail(parent, kind, key, label) {
      let item = parent.children.find(child => child.kind === kind && child.key === key);
      if (!item) {
        item = {kind, key, label, children:[]};
        parent.children.push(item);
      }
      item.match = true;
      return item;
    }
    for (const row of result?.rows || []) {
      const doc = documents.get(row.document);
      if (!doc || (row.version != null && row.version !== doc.root.version)) continue;
      doc.root.match = doc.match = true;
      const parent = row.page ? detail(doc, "page", row.page, "Page " + row.page) : doc;
      if (row.fragment) detail(parent, "fragment", row.fragment, "Fragment " + row.fragment);
    }
    return [...groups.values()];
  }

  function mount(host, {onSelect, related = false} = {}) {
    host.append(template.content.cloneNode(true));
    const stage = host.querySelector(".inv-graph-stage");
    const canvas = stage.querySelector("canvas");
    const context = canvas.getContext("2d");
    const nodeLabel = stage.querySelector(".inv-graph-node-label");
    const help = stage.querySelector("[data-graph-help]");
    const graphId = "inv-graph-" + (++sequence);
    help.id = graphId + "-help";
    canvas.setAttribute("aria-describedby", help.id);
    const zoomOutput = stage.querySelector("[data-graph-zoom]");
    const legend = stage.querySelector(".inv-graph-legend");
    if (related) {
      legend.hidden = true;
      stage.querySelector(".inv-graph-footer").hidden = true;
      canvas.setAttribute("aria-label", "3D related documents");
      help.querySelector("span").textContent = "pin the document link and relationship";
      nodeLabel.addEventListener("keydown", event => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        selectNode(null);
        canvas.focus({preventScroll:true});
      });
    }
    const concepts = stage.querySelector("[data-graph-nodes]");
    const relations = stage.querySelector("[data-graph-links]");
    const updated = stage.querySelector("[data-graph-updated]");
    const version = stage.querySelector("[data-graph-version]");
    const palette = ["#bf3e30","#086ab2","#27763b","#aa5402","#67539c","#00766e","#9d3866"];
    const highlighted = new Set();
    let catalog, hasMatches;
    const controls = Object.fromEntries([...stage.querySelectorAll("[data-graph-action]")]
      .map(button => [button.dataset.graphAction, button]));
    (related ? controls.focus : controls.filter).remove();
    const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    const origin = {x:0, y:0, z:0};
    let nodes = [], links = [], projected = [], selectedNode, pinned, hovered;
    let panX = 0, panY = 0;
    let focusMotion;
    let zoom = 1, yaw = -.45, pitch = .28, target = origin, radius = 1, drag;
    let rotating = !reducedMotion.matches, visible = false, frame = 0, previousTime;
    let width = 0, height = 0;

    // Place each group on a sphere with evenly spaced latitudes.
    function position(index, count, distance) {
      const y = 1 - 2 * (index + .5) / count;
      const angle = index * Math.PI * (3 - Math.sqrt(5));
      const band = Math.sqrt(1 - y * y);
      return {x:distance * band * Math.cos(angle), y:distance * y, z:distance * band * Math.sin(angle)};
    }

    function addNodes(items, parent, depth, colors) {
      const anchor = parent || origin;
      const distance = [.7, .33, .19, .09][Math.min(depth, 3)];
      items.forEach((item, index) => {
        const offset = !parent && items.length === 1 ? origin : position(index, items.length, distance);
        const node = {
          id:item.id, kind:item.kind, label:item.label, match:item.match,
          page:item.kind === "page" ? item.key : parent?.page,
          fragment:item.kind === "fragment" ? item.key : undefined,
          template:parent?.template || item.template, color:parent?.color || colors.get(item.template),
          document:item.kind === "document" ? item.id : parent?.document,
          x: anchor.x + offset.x, y: anchor.y + offset.y, z: anchor.z + offset.z
        };
        nodes.push(node);
        if (parent) links.push([parent, node]);
        if (!selectedNode && node.kind === "document" && node.match) selectedNode = node;
        if (item.children?.length) addNodes(item.children, node, depth + 1, colors);
      });
    }

    // The first PDF is the center. Stagger depth around the ring so rotation
    // separates neighbors without implying links between unrelated documents.
    function setRelated(files) {
      const all = files.map(({name, templateOnly, link, reason}, index) => {
        const angle = (index - 1) * 2 * Math.PI / Math.max(1, files.length - 1);
        const point = index ? {x:.78 * Math.cos(angle), y:.78 * Math.sin(angle), z:index % 2 ? .29 : -.29} : origin;
        return {...point, document:index, kind:"document", label:name, templateOnly, link, reason,
          color:index ? palette[1] : palette[0], size:index ? 6 : 8};
      });
      const filter = controls.filter;
      const matches = all.filter(node => !node.templateOnly);
      function filterRelated(active) {
        filter.setAttribute("aria-pressed", String(active));
        filter.title = active ? "Show all documents" : "Show only documents with shared identifiers";
        filter.firstElementChild.toggleAttribute("hidden", active);
        filter.lastElementChild.toggleAttribute("hidden", !active);
        nodes = active ? matches : all;
        links = nodes.slice(1).map(node => [nodes[0], node]);
        projected = [];
        if (selectedNode && !nodes.includes(selectedNode)) selectNode(null);
        else updateHighlights();
      }
      filter.disabled = !context || matches.length === all.length;
      filter.onclick = () => filterRelated(nodes === all);
      radius = .9;
      fitGraph();
      filterRelated(false);
    }

    function setScene(files, result) {
      const groups = buildScene(files, result);
      if (catalog !== files) {
        catalog = files;
        // Stable fingerprint of the ordered, authorized topology, independent of selection.
        let hash = 2166136261;
        for (const char of JSON.stringify(files)) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
        version.textContent = (hash >>> 0).toString(16).padStart(8, "0");
        const now = new Date();
        updated.textContent = now.toLocaleDateString("es-PE", {day:"2-digit",month:"2-digit",year:"numeric"})
          .replaceAll("/", "-") + " " + now.toLocaleTimeString("es-PE", {hourCycle:"h23"});
      }
      const names = [...new Set(groups.map(root => root.template))].sort();
      const colors = new Map(names.map((name, index) => [name, palette[index] ||
        "hsl(" + (index * 137.5 % 360) + " 63% 32%)"]));
      legend.replaceChildren();
      for (const [name, color] of colors) {
        const button = document.createElement("button");
        button.type = "button";
        button.style.setProperty("--graph-node", color);
        button.textContent = name;
        button.setAttribute("aria-pressed", "false");
        button.onclick = () => {
          if (highlighted.has(name)) highlighted.delete(name);
          else highlighted.add(name);
          button.setAttribute("aria-pressed", String(highlighted.has(name)));
          updateHighlights();
        };
        legend.append(button);
      }
      nodes = [];
      links = [];
      projected = [];
      selectedNode = null;
      addNodes(groups, null, 0, colors);
      radius = nodes.reduce((max, node) => Math.max(max, Math.hypot(node.x, node.y, node.z)), .5);
      const matches = nodes.filter(node => node.match && node.kind === "document");
      focusMotion = null;
      if (matches.length) {
        const center = {x:0, y:0, z:0};
        for (const node of matches) {
          center.x += node.x / matches.length;
          center.y += node.y / matches.length;
          center.z += node.z / matches.length;
        }
        const scale = matches.length === 1 ? 1.5 : 1;
        focusMotion = {start:performance.now(), from:target, center, panX, panY, zoom, scale};
      } else {
        target = origin;
        panX = panY = 0;
        setZoom(1);
      }
      pinned = hovered = null;
      highlighted.clear();
      updateHighlights();
    }

    function updateHighlights() {
      const selection = selectedNode?.document != null && !nodes.some(node => node.match);
      for (const node of nodes) {
        node.highlight = node.match || (selection && node.document === selectedNode.document);
      }
      if (selection) {
        for (const [from, to] of links) {
          if (to.kind === "document" && to.document === selectedNode.document) from.highlight = true;
        }
      }
      // The legend colors branches independently of the answer's evidence counts.
      hasMatches = nodes.some(node => node.highlight) || highlighted.size > 0;
      concepts.textContent = nodes.filter(node => node.highlight).length + "/" + nodes.length;
      relations.textContent = links.filter(([, to]) => to.highlight).length + "/" + links.length;
      if (!related) controls.focus.disabled = !selectedNode || !context;
      for (const action of ["zoom-in", "zoom-out", "fit", "motion"]) {
        controls[action].disabled = !nodes.length || !context;
      }
      labelNode();
    }

    function project(node) {
      const x = node.x - target.x;
      const y = node.y - target.y;
      const z = node.z - target.z;
      const side = x * Math.cos(yaw) + z * Math.sin(yaw);
      const depth = -x * Math.sin(yaw) + z * Math.cos(yaw);
      const up = y * Math.cos(pitch) - depth * Math.sin(pitch);
      const toward = y * Math.sin(pitch) + depth * Math.cos(pitch);
      const perspective = 4 / (4 - toward);
      const scale = .43 * Math.min(width, height) * zoom * perspective / radius;
      const size = node.size || (node.kind === "template" ? 6 : node.kind === "document" ? 4 : node.kind === "fragment" ? 1.4 : 2.5);
      return {node, x:width / 2 + panX + side * scale, y:height / 2 + panY - up * scale,
        z:toward, r:size * perspective * Math.sqrt(zoom)};
    }

    function animateFocus(time) {
      const move = focusMotion;
      if (!move) return 1;
      const t = reducedMotion.matches ? 1 : Math.min(1, Math.max(0, time - move.start) / 360);
      const progress = 1 - (1 - t) ** 3;
      const mix = (from, to) => from + (to - from) * progress;
      target = {x:mix(move.from.x, move.center.x), y:mix(move.from.y, move.center.y), z:mix(move.from.z, move.center.z)};
      panX = mix(move.panX, 0);
      panY = mix(move.panY, 0);
      zoom = mix(move.zoom, move.scale);
      zoomOutput.textContent = Math.round(zoom * 100) + "%";
      if (t === 1) focusMotion = null;
      return progress;
    }

    function draw(time) {
      frame = 0;
      const progress = animateFocus(time);
      const running = visible && !document.hidden && rotating && !drag && nodes.length > 0;
      if (running && previousTime !== undefined) yaw += Math.min(time - previousTime, 48) * .000075;
      previousTime = running ? time : undefined;
      context.clearRect(0, 0, width, height);
      const positions = new Map(nodes.map(node => [node, project(node)]));
      projected = [...positions.values()].sort((a, b) => a.z - b.z);
      for (const [from, to] of links) {
        const a = positions.get(from), b = positions.get(to);
        const active = to.highlight || highlighted.has(to.template);
        const depth = (a.z + b.z) / 2;
        context.beginPath();
        context.moveTo(a.x, a.y);
        if (related) context.setLineDash(to.templateOnly ? [4,4] : []);
        context.lineTo(b.x, b.y);
        context.strokeStyle = active ? to.color : "#58657d";
        context.lineWidth = active ? .8 + 1.1 * progress : .8;
        context.globalAlpha = active ? .4 + .55 * progress : hasMatches ? .4 - .24 * progress : Math.min(.6, Math.max(.18, .39 + depth * .2));
        if (related && !active) context.globalAlpha = .55;
        context.stroke();
      }
      if (related) context.setLineDash([]);
      for (const {node, x, y, r, z} of projected) {
        const active = node.highlight || highlighted.has(node.template) || node === selectedNode || (related && node === nodes[0]);
        const brightness = active ? .8 + .2 * progress : hasMatches ? .8 - .45 * progress : Math.min(1, Math.max(.48, .8 + z * .21));
        context.fillStyle = active || node.kind === "template" ? node.color : "#57627a";
        // The wide, faint pass gives each real node a halo without adding points to the scene.
        context.beginPath();
        context.arc(x, y, r * (active ? 3.1 : 2.2), 0, Math.PI * 2);
        context.globalAlpha = brightness * (active ? .15 : .08);
        context.fill();
        context.beginPath();
        context.arc(x, y, r, 0, Math.PI * 2);
        context.globalAlpha = brightness;
        context.fill();
        if (node === selectedNode || node.match) {
          context.beginPath();
          context.arc(x, y, r + 4, 0, Math.PI * 2);
          context.strokeStyle = node === selectedNode ? "#172338" : node.color;
          context.lineWidth = 1;
          context.stroke();
        }
      }
      context.globalAlpha = 1;
      positionCard(positions.get(pinned || hovered || selectedNode));
      if (running || focusMotion) requestDraw();
    }

    function requestDraw() {
      if (context && !frame) frame = requestAnimationFrame(draw);
    }

    function resizeCanvas() {
      if (!context) return;
      const bounds = canvas.getBoundingClientRect();
      width = bounds.width;
      height = bounds.height;
      const ratio = Math.min(2, devicePixelRatio || 1);
      canvas.width = Math.max(1, Math.round(width * ratio));
      canvas.height = Math.max(1, Math.round(height * ratio));
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      requestDraw();
    }

    function setZoom(value) {
      focusMotion = null;
      zoom = Math.max(.5, Math.min(4, value));
      zoomOutput.textContent = Math.round(zoom * 100) + "%";
      requestDraw();
    }

    function setRotation(value) {
      rotating = value;
      controls.motion.setAttribute("aria-pressed", String(value));
      const label = value ? "Pause" : "Resume";
      controls.motion.title = label;
      controls.motion.setAttribute("aria-label", label);
      controls.motion.querySelector("[data-graph-pause]").toggleAttribute("hidden", !value);
      controls.motion.querySelector("[data-graph-play]").toggleAttribute("hidden", value);
      requestDraw();
    }

    function turn(deltaX, deltaY) {
      focusMotion = null;
      yaw += deltaX;
      pitch = Math.max(-1.45, Math.min(1.45, pitch + deltaY));
      requestDraw();
    }

    controls["zoom-in"].onclick = () => setZoom(zoom * 1.25);
    controls["zoom-out"].onclick = () => setZoom(zoom / 1.25);
    function fitGraph() {
      panX = panY = 0;
      target = origin;
      yaw = -.45;
      pitch = .28;
      setZoom(1);
    }
    controls.fit.onclick = fitGraph;
    if (!related) controls.focus.onclick = () => {
      panX = panY = 0;
      target = selectedNode;
      setZoom(1.5);
    };
    controls.motion.onclick = () => setRotation(!rotating);
    canvas.addEventListener("wheel", event => {
      if (!nodes.length || !context || event.ctrlKey || event.metaKey || !event.deltaY) return;
      event.preventDefault();
      const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? height : 1);
      setZoom(zoom * Math.exp(Math.max(-.25, Math.min(.25, -pixels * .002))));
    }, {passive:false});

    canvas.addEventListener("keydown", event => {
      if (!nodes.length) return;
      switch (event.key) {
        case "ArrowRight": turn(.18, 0); break;
        case "ArrowLeft": turn(-.18, 0); break;
        case "ArrowUp": turn(0, -.18); break;
        case "ArrowDown": turn(0, .18); break;
        case "+": setZoom(zoom * 1.25); break;
        case "-": setZoom(zoom / 1.25); break;
        case "Escape":
          if (!selectedNode && !hovered) return;
          selectNode(null);
          event.stopPropagation();
          break;
        case "Home": controls.fit.click(); break;
        case "PageUp": stepDocument(-1); break;
        case "PageDown": stepDocument(1); break;
        default: return;
      }
      event.preventDefault();
    });
    canvas.addEventListener("contextmenu", event => {
      if (event.button === 2 && nodes.length) event.preventDefault();
    });
    canvas.addEventListener("pointerdown", event => {
      if (![0, 2].includes(event.button) || drag || !nodes.length) return;
      focusMotion = null;
      drag = {id:event.pointerId, rotate:event.button === 2, x:event.clientX, y:event.clientY, moved:false};
      canvas.setPointerCapture(event.pointerId);
      requestDraw();
    });
    function nodeAtPointer(event) {
      const bounds = canvas.getBoundingClientRect();
      const x = event.clientX - bounds.left, y = event.clientY - bounds.top;
      let closest, best = Infinity;
      for (const point of projected) {
        const distance = Math.hypot(point.x - x, point.y - y);
        if (distance <= (related ? Math.max(14, point.r + 5) : point.r + 5) && distance <= best) {
          best = distance;
          closest = point.node;
        }
      }
      return closest;
    }

    let labeled, labelPinned;
    async function readFragment(node, output) {
      let excerpt;
      try {
        const data = await apex.server.process("GRAPH_FRAGMENT", {
          x01:node.document, x02:node.page, x03:node.fragment
        }, {dataType:"json", timeout:15000, error() {}});
        excerpt = data.excerpt?.trim();
      } catch {
        // Keep the source reference available if the request fails.
      }
      if (!nodeLabel.contains(output)) return;
      output.textContent = excerpt || "Text unavailable.";
      output.removeAttribute("aria-busy");
      requestDraw();
    }

    function labelNode(node) {
      hovered = node;
      requestDraw();
      const current = pinned || hovered || selectedNode;
      if (current === labeled && Boolean(pinned) === labelPinned) return;
      labeled = current;
      labelPinned = Boolean(pinned);
      nodeLabel.textContent = current?.label || "";
      if (related) {
        if (current) nodeLabel.style.setProperty("--graph-accent", current.color);
        nodeLabel.classList.toggle("is-pinned", Boolean(pinned));
        if (pinned) {
          const reason = document.createElement("small");
          reason.textContent = pinned.reason;
          nodeLabel.replaceChildren(pinned.link || pinned.label, reason);
        }
        return;
      }
      if (current?.fragment && current.page) {
        const file = document.createElement("span");
        file.className = "inv-graph-file";
        file.textContent = catalog.find(doc => doc.id === current.document)?.name || "";
        const source = document.createElement("span");
        source.className = "inv-graph-source";
        source.textContent = "Page " + current.page + " · " + current.label;
        nodeLabel.replaceChildren(file, source);
        if (pinned) {
          const output = document.createElement("span");
          output.className = "inv-graph-excerpt";
          output.setAttribute("aria-busy", "true");
          nodeLabel.append(output);
          readFragment(current, output);
        }
      }
    }

    function positionCard(point) {
      if (!point) return;
      const {x,y} = point;
      const offscreen = x < 0 || x > width || y < 0 || y > height;
      nodeLabel.hidden = offscreen && !(related && pinned);
      if (nodeLabel.hidden) return;
      const w = nodeLabel.offsetWidth, h = nodeLabel.offsetHeight;
      const left = Math.max(6, Math.min(width - w - 6, x - w / 2));
      const below = y < h + (related ? 62 : 24);
      const top = below ? y + 18 : y - h - 18;
      const boundedTop = related ? Math.max(44, Math.min(height - h - 6, top)) : top;
      nodeLabel.classList.toggle("is-detached", offscreen || top !== boundedTop);
      nodeLabel.style.transform = "translate(" + left + "px," + boundedTop + "px)";
      nodeLabel.style.setProperty("--pin", (x - left) + "px");
      nodeLabel.classList.toggle("is-below", below);
    }

    function selectNode(node) {
      focusMotion = null;
      selectedNode = node;
      pinned = node;
      if (related && node && rotating) setRotation(false);
      if (target !== origin) target = node || origin;
      updateHighlights();
      if (node?.document != null) onSelect?.(node.document);
    }

    function stepDocument(direction) {
      const documents = nodes.filter(node => node.kind === "document");
      if (!documents.length) return;
      const current = documents.indexOf(selectedNode);
      const next = current < 0 ? (direction > 0 ? 0 : documents.length - 1)
        : (current + direction + documents.length) % documents.length;
      selectNode(documents[next]);
    }

    canvas.addEventListener("pointerleave", () => labelNode());
    canvas.addEventListener("pointermove", event => {
      if (drag?.id !== event.pointerId) {
        if (!pinned) labelNode(nodeAtPointer(event));
        return;
      }
      const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      drag.moved = true;
      drag.x = event.clientX;
      drag.y = event.clientY;
      if (drag.rotate) turn(dx * .009, dy * .009);
      else {
        panX += dx;
        panY += dy;
        requestDraw();
      }
    });
    canvas.addEventListener("pointerup", event => {
      if (drag?.id !== event.pointerId) return;
      if (!drag.rotate && !drag.moved) selectNode(nodeAtPointer(event));
      drag = undefined;
      requestDraw();
    });
    function cancelDrag(event) {
      if (drag?.id !== event.pointerId) return;
      drag = undefined;
      requestDraw();
    }
    canvas.addEventListener("pointercancel", cancelDrag);
    canvas.addEventListener("lostpointercapture", cancelDrag);
    reducedMotion.addEventListener("change", event => setRotation(!event.matches));
    document.addEventListener("visibilitychange", requestDraw);
    new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; requestDraw(); }).observe(canvas);
    resizeCanvas();
    new ResizeObserver(resizeCanvas).observe(canvas);
    setRotation(rotating);
    updateHighlights();
    return {setScene:related ? setRelated : setScene, available: Boolean(context)};
  }

  return {mount};
})();
