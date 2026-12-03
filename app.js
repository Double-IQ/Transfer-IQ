(() => {
  const $ = (id) => document.getElementById(id);
  const dialog = $("siteDialog");
  const sites = [];
  let authenticated = false;
  const API = "/api/v1";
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
      $("engineDetail").textContent = data.capabilities?.connections ? "Authenticated engine ready" : "Engine online · secure setup/login required";
    } catch (_) {
      setEngine(false, "ENGINE DISCONNECTED", "Start the TransferIQ engine to enable file operations");
    }
  }
  function csrfToken(){return document.cookie.split("; ").find(x=>x.startsWith("transferiq_csrf="))?.split("=").slice(1).join("=")||"";}
  async function api(path, options={}) {
    const headers={"Content-Type":"application/json",...(options.headers||{})};
    if(!["GET","HEAD"].includes((options.method||"GET").toUpperCase()))headers["X-CSRF-Token"]=csrfToken();
    const response=await fetch(API+path,{...options,headers,credentials:"same-origin"});
    if(response.status===401)authenticated=false;
    if(!response.ok){let msg="Request failed ("+response.status+")";try{msg=(await response.json()).error?.message||msg;}catch(_){}throw new Error(msg);}
    return response.status===204?null:response.json();
  }
  async function ensureLogin(){
    try{await api("/auth/session");authenticated=true;return true;}catch(e){if(!/Authentication required/.test(e.message))throw e;}
    const password=prompt("TransferIQ engine login password (HTTPS required):");
    if(password===null)return false;
    await api("/auth/login",{method:"POST",body:JSON.stringify({password})});
    authenticated=true;return true;
  }
  function protocolValue(){return $("protocol").value==="FTP"?"ftp":$("protocol").value==="FTPS"?"ftps_explicit":"sftp";}
  function renderProfiles(){
    const select=$("connectionSelect");select.replaceChildren(new Option("Select a saved connection",""));
    sites.forEach(site=>select.append(new Option(site.name+" · "+site.protocol.toUpperCase(),site.id)));
  }
  async function loadProfiles(){
    if(!authenticated)return;
    try{const result=await api("/connections");sites.splice(0,sites.length,...result.data);renderProfiles();}
    catch(e){$("pageSubtitle").textContent="Could not load saved sites: "+e.message;}
  }
  function openSiteDialog(){ $("siteForm").reset();$("dialogTitle").textContent="New connection";$("port").value=$("protocol").value==="SFTP"?"22":"21";dialog.showModal();}
  $("newSite").addEventListener("click",openSiteDialog);
  $("openSites").addEventListener("click",openSiteDialog);
  $("engineConnect").addEventListener("click",async()=>{await checkEngine();try{if(await ensureLogin())await loadProfiles();}catch(e){alert(e.message);}});
  $("protocol").addEventListener("change",()=>{$("port").value=$("protocol").value==="SFTP"?"22":"21";});
  $("siteForm").addEventListener("submit",async event=>{
    event.preventDefault();
    const site={name:$("siteName").value.trim(),protocol:protocolValue(),host:$("host").value.trim(),port:Number($("port").value),username:$("username").value.trim()};
    if(!site.name||!site.host||!site.username){alert("Please enter the site name, host and username.");return;}
    try{
      if(location.protocol!=="https:"){alert("Profile login and saving require HTTPS. The engine intentionally refuses insecure credential requests.");return;}
      if(!await ensureLogin())return;
      const result=await api("/connections",{method:"POST",body:JSON.stringify(site)});
      const saved=result.data;const password=$("password").value;
      if(password){
        try{await api("/connections/"+encodeURIComponent(saved.id)+"/credential",{method:"POST",body:JSON.stringify({method:"password",password})});}
        catch(e){alert("Profile saved, but its password was not stored in the secure OS vault: "+e.message);}
      }
      dialog.close();await loadProfiles();
      $("pageTitle").textContent="Site Manager";
      $("pageSubtitle").textContent="Saved profiles are stored in the engine. Remote browsing and transfers are still being implemented.";
      $("password").value="";
    }catch(e){alert("Could not save connection: "+e.message);}
  });
  $("connectionSelect").addEventListener("change",()=>{
    const site=sites.find(x=>x.id===$("connectionSelect").value);
    if(site){$("remotePath").textContent=site.host+":"+site.port;$("remoteFiles").innerHTML='<div class="empty-state"><span class="empty-icon">⌁</span><strong>Profile selected</strong><p>Remote browsing is not enabled yet. The saved profile is ready for the upcoming connect workflow.</p></div>';}
  });
  document.querySelectorAll(".nav-item").forEach(button=>button.addEventListener("click",()=>{
    document.querySelectorAll(".nav-item").forEach(item=>item.classList.toggle("active",item===button));
    const [title,subtitle]=pages[button.dataset.view];$("pageTitle").textContent=title;$("pageSubtitle").textContent=subtitle;
    if(button.dataset.view==="sites")loadProfiles();
  }));
  $("chooseFiles").addEventListener("click",()=>{});
  $("settingsButton").addEventListener("click",()=>alert("Engine settings will be available as the authenticated engine workflow is completed."));
  checkEngine();
  if("serviceWorker" in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("/sw.js").catch(()=>{}));
})();