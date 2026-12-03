(() => {
  const $ = (id) => document.getElementById(id);
  const dialog = $("siteDialog");
  const sites = [];
  const pages = {
    transfer:["Transfer workspace","Connect to an engine to manage your files and transfers."],
    sites:["Site Manager","Create and organise your FTP, FTPS and SFTP connections."],
    queue:["Transfer queue","Monitor active, queued and completed transfers."],
    history:["Transfer history","Review previous transfer activity."]
  };
  function setEngine(online, label, detail) {
    $("engineDot").parentElement.classList.toggle("online", online);
    $("engineLabel").textContent = label;
    $("engineDetail").textContent = detail;
    $("engineMode").textContent = online ? "Local engine connected" : "Not connected";
  }
  async function checkEngine() {
    try {
      const response = await fetch("/api/health", {cache:"no-store"});
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      setEngine(true, "ENGINE ONLINE", data.service || "Local engine ready");
    } catch (_) {
      setEngine(false, "ENGINE DISCONNECTED", "Start the TransferIQ engine to enable file operations");
    }
  }
  function openSiteDialog() { $("siteForm").reset(); $("dialogTitle").textContent="New connection"; $("port").value=$("protocol").value==="SFTP"?"22":"21"; dialog.showModal(); }
  $("newSite").addEventListener("click",openSiteDialog);
  $("openSites").addEventListener("click",openSiteDialog);
  $("engineConnect").addEventListener("click",checkEngine);
  $("protocol").addEventListener("change",()=>{$("port").value=$("protocol").value==="SFTP"?"22":"21";});
  $("siteForm").addEventListener("submit",(event)=>{
    event.preventDefault();
    const site={name:$("siteName").value.trim(),protocol:$("protocol").value,host:$("host").value.trim(),port:Number($("port").value),username:$("username").value.trim()};
    if(!site.name||!site.host)return;
    sites.push(site);
    const option=document.createElement("option");option.value=String(sites.length-1);option.textContent=site.name+" · "+site.protocol; $("connectionSelect").append(option);
    dialog.close();
    $("pageTitle").textContent="Site Manager";
    $("pageSubtitle").textContent="Profile added to this session preview. Engine-backed saving and connection testing are coming next.";
  });
  $("connectionSelect").addEventListener("change",()=>{
    const site=sites[Number($("connectionSelect").value)];
    if(site){$("remotePath").textContent=site.host+":"+site.port;$("remoteFiles").innerHTML='<div class="empty-state"><span class="empty-icon">⌁</span><strong>Ready to connect</strong><p>Engine-backed protocol connection is not enabled in this preview.</p></div>';}
  });
  document.querySelectorAll(".nav-item").forEach(button=>button.addEventListener("click",()=>{
    document.querySelectorAll(".nav-item").forEach(item=>item.classList.toggle("active",item===button));
    const [title,subtitle]=pages[button.dataset.view];$("pageTitle").textContent=title;$("pageSubtitle").textContent=subtitle;
  }));
  $("chooseFiles").addEventListener("click",()=>{});
  $("settingsButton").addEventListener("click",()=>alert("Engine settings will be available when the engine connection is implemented."));
  checkEngine();
  if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("/sw.js").catch(()=>{}));
})();