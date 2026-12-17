// Controls for the local comparison only. Profile assets remain plain SVG images.
function compareHeadings(profile, assets = {}) {
    const centered = new Map();
    const pictures = [];
    function register(name, node, attr = "src") {
        centered.set(name, node.getAttribute(attr));
        pictures.push({name, node, attr});
    }
    const pins = Array.from(profile.firstElementChild.querySelectorAll("a img"));
    pins.forEach((node, i) => register("biome-" + (i + 1) + ".svg", node));
    const calendar = profile.children[1];
    for (const [layout, condition] of [["desktop", "max-width"], ["mobile", "min-width"]]) {
        const marker = calendar.querySelector('source[media^="(' + condition + '"]');
        register("calendar/" + layout + "-band-0.svg", marker.closest("picture").querySelector("img"));
    }
    const skills = profile.querySelector('img[alt^="Skills:"]');
    const end = profile.querySelector('img[alt^="Open source:"]');
    for (const [layer, image] of [["nether", skills], ["end", end]]) {
        register(layer + ".svg", image);
        const sources = image.closest("picture").querySelectorAll("source");
        register(layer + "-mobile.svg", sources[0], "srcset");
        register(layer + "-tablet.svg", sources[1], "srcset");
    }
    function url(mode, name) {
        if (mode === "center") return centered.get(name);
        // The left study kept the previous sky and cave. Only its lower images differ.
        const variant = mode === "left" && /^(end|nether)/.test(name) ? "left" : "original";
        const key = "art/" + variant + "/" + name;
        return assets[key] || key;
    }

    const host = document.createElement("div");
    host.id = "heading-preview";
    const ui = host.attachShadow({mode: "open"});
    if (profile.matches("main")) {
        document.body.prepend(host);
        host.dataset.local = "";
    } else {
        document.body.append(host);
    }
    const icons = {
        left: '<path d="M3 4h18M3 9h12M3 14h18M3 19h9"/>',
        center: '<path d="M3 4h18M6 9h12M3 14h18M7 19h10"/>',
        split: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M12 4v16"/>',
        desktop: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4m-5 0h10"/>',
        mobile: '<rect x="6" y="2" width="12" height="20" rx="2"/><path d="M11 18h2"/>',
        open: '<path d="M5 19 19 5M6 5h13v13"/>',
        close: '<path d="M6 6l12 12M6 18 18 6"/>'
    };
    function icon(name) {
        return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + icons[name] + '</svg>';
    }
    ui.innerHTML = `
    <style>
      :host{font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;color:#f0f6fc}
      *{box-sizing:border-box}
      button{font:inherit;font-weight:500;color:inherit;cursor:pointer;display:inline-flex;gap:7px;align-items:center;justify-content:center;background:transparent;border:1px solid transparent;padding:5px 10px;border-radius:6px;white-space:nowrap}
      button:hover{background:#252d37;color:#fff}
      button:focus-visible{outline:2px solid #58a6ff;outline-offset:2px}
      .group{display:flex;background:#0d1117;border:1px solid #30363d;border-radius:8px;padding:3px;color:#aeb9c5;gap:2px;font-size:13px}
      button[aria-pressed=true]{background:#2d3440;color:white;box-shadow:0 1px 3px #0004}
      .dock{z-index:2147483645;position:fixed;bottom:18px;left:18px;padding:10px;border-radius:12px;border:1px solid #3d444d;background:#161b22;box-shadow:0 8px 34px #0008}
      .dock header{padding:0 3px 8px;font-size:13px;font-weight:600}
      .dock .group button{flex:1;padding:5px 9px}
      header,.bar,.cap{display:flex;align-items:center;gap:12px;justify-content:space-between}
      .compare,.view{padding:3px 6px;color:#79c0ff;font-size:13px}
      dialog{width:100vw;max-width:none;max-height:none;height:100dvh;margin:0;border:0;padding:0;background:#0d1117;color:#f0f6fc;overscroll-behavior:contain;scrollbar-color:#343b44 #0d1117;outline:none}
      dialog::backdrop{background:#0d1117}
      .bar{background:#010409;border-bottom:1px solid #30363d;padding:11px 24px;position:sticky;top:0;z-index:1}
      .title{display:flex;align-items:center;gap:10px;font-weight:600;line-height:1.2;font-size:15px;outline:none}
      .title svg{width:21px;height:21px;color:#9198a1}
      .tools{display:flex;align-items:center;gap:18px}
      .close{color:#b1bac4;border:1px solid #30363d;width:32px;height:32px;padding:0}
      .columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;width:min(calc(100% - 48px),1720px,max(970px,calc(150dvh - 230px)));margin:16px auto 24px}
      .columns.phone{max-width:min(954px,calc(122dvh - 190px))}
      .cap{padding:0 2px 10px;gap:5px}
      .cap h2{font-size:16px;letter-spacing:-.2px;display:flex;font-weight:600;gap:9px;align-items:center;margin:0}
      .cap h2 svg{color:#9198a1}
      .view svg{width:14px;height:14px}
      .stack{display:grid;gap:9px}
      .slice{display:flex;width:100%;overflow:hidden;background:#0a0d12;border-radius:5px;outline:1px solid #ffffff12;outline-offset:-1px;position:relative}
      .slice img{display:block;width:100%;height:auto;align-self:flex-start;min-width:0}
      .slice:first-child img{flex:1 1 0;width:0}
      .slice:last-child:after{content:"";position:absolute;inset:auto 0 0;height:12%;background:linear-gradient(transparent,#080b12aa);pointer-events:none}
      :host([data-local]){display:block;position:sticky;top:0;z-index:10}
      :host([data-local]) .dock{position:static;transform:none;border:none;box-shadow:none;max-width:896px;border-radius:0;margin:0 auto;align-items:center;justify-content:center;background:#0d1117;gap:18px}
      :host([data-local]) .dock{display:flex}
      :host([data-local]) .dock[hidden]{visibility:hidden}
      :host([data-local]) .dock header{padding:0 3px}
      @media(max-width:570px){:host([data-local]) .dock{gap:6px;flex-wrap:wrap}:host([data-local]) .dock header{font-size:0;gap:0}.dock .group button{padding:5px 6px}}
      @media(max-width:1080px){.dock{left:50%;transform:translateX(-50%);bottom:12px}.columns{gap:14px;width:calc(100% - 28px)}}
      @media(max-width:760px){
          .bar{padding:10px 12px}.title{font-size:14px}.title svg,.cap svg,.group.device span{display:none}.tools{gap:9px}
          .columns{width:calc(100% - 20px);gap:9px;margin-top:12px}.cap{align-items:baseline;flex-wrap:wrap}
          .cap h2{font-size:14px}.view{font-size:12px;padding:3px 0}.stack{gap:6px}.slice{border-radius:3px}
      }
    </style>
    <div class="dock">
      <header>Headings <button type="button" class="compare">${icon("split")} Compare</button></header>
      <div class="group" role="group" aria-label="Heading style">
        <button type="button" data-style="original">Original</button>
        <button type="button" data-style="left">${icon("left")} Left</button>
        <button type="button" data-style="center">${icon("center")} Centered</button>
      </div>
    </div>
    <dialog aria-label="Compare profile headings">
      <div class="bar">
        <div class="title" tabindex="-1" autofocus>${icon("split")} Heading comparison</div>
        <div class="tools">
          <div class="device group" role="group" aria-label="Compare layouts">
            <button type="button" data-width="desktop" aria-label="Desktop">${icon("desktop")}<span>Desktop</span></button>
            <button type="button" data-width="mobile" aria-label="Mobile">${icon("mobile")}<span>Mobile</span></button>
          </div>
          <button type="button" class="close" aria-label="Back to profile" title="Back to profile (Esc)">${icon("close")}</button>
        </div>
      </div>
      <div class="columns">${["left","center"].map(mode=>`
        <section>
          <div class="cap">
            <h2>${icon(mode)}${mode === "left" ? "Left-aligned" : "Centered"}</h2>
            <button type="button" class="view" data-open="${mode}">View in profile ${icon("open")}</button>
          </div>
          <div class="stack" data-column="${mode}"></div>
        </section>`).join("")}</div>
    </dialog>`;

    const dialog = ui.querySelector("dialog");
    const dock = ui.querySelector(".dock");
    const toggle = ui.querySelector(".compare");
    const columns = ui.querySelector(".columns");
    let layout = innerWidth < 760 ? "mobile" : "desktop";

    function apply(mode) {
        for (const {name,node,attr} of pictures) {
            const src = url(mode,name);
            if (node.getAttribute(attr) !== src) node.setAttribute(attr,src);
        }
        for (const btn of ui.querySelectorAll("[data-style]")) {
            btn.setAttribute("aria-pressed",btn.dataset.style === mode);
        }
    }
    function showColumns(value) {
        layout = value;
        const mobile = value === "mobile";
        columns.classList.toggle("phone",mobile);
        for(const btn of ui.querySelectorAll("[data-width]")) {
            btn.setAttribute("aria-pressed",btn.dataset.width===value);
        }
        for(const stack of ui.querySelectorAll(".stack")) {
            const mode=stack.dataset.column;
            function slice(ratio,files) {
                const box=document.createElement("div");
                box.className="slice";
                box.style.aspectRatio=ratio;
                for(const name of files) {
                    const im=new Image();
                    im.alt="";
                    im.src=url(mode,name);
                    box.append(im);
                }
                return box;
            }
            stack.replaceChildren(
                slice((160*pins.length)+"/365",pins.map((_,i)=>"biome-"+(i+1)+".svg")),
                slice((mobile?"440":"860")+"/109",["calendar/"+layout+"-band-0.svg"]),
                slice(mobile?"396/137":"860/443",[mobile?"nether-mobile.svg":"nether.svg"]),
                slice(mobile?"396/251":"860/265",[mobile?"end-mobile.svg":"end.svg"])
            );
        }
    }
    function compare() {
        showColumns(layout);
        dialog.showModal();
        dialog.scrollTop=0;
        dock.hidden=true;
    }
    dialog.addEventListener("close",()=>{
        dock.hidden=false;
        for(const stack of ui.querySelectorAll(".stack"))stack.replaceChildren();
        toggle.focus({preventScroll:true});
    });
    ui.addEventListener("click", event=>{
        const btn=event.target.closest("button");
        if(!btn)return;
        if(btn.dataset.width)showColumns(btn.dataset.width);
        if(btn.dataset.style)apply(btn.dataset.style);
        if(btn.dataset.open){apply(btn.dataset.open);dialog.close();}
        if(btn===toggle)compare();
        if(btn.classList.contains("close"))dialog.close();
    });
    apply("center");
    compare();
}
