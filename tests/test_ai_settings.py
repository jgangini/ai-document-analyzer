"""Exercise profiles and the isolated team test using the same browser harness as other APEX pages."""

import re
import unittest

import test_apex_ui as ui


@unittest.skipUnless(ui.BROWSER, "A local Chromium browser is required for the APEX controls test")
class TeamSettingsTest(unittest.TestCase):
    def test_profiles_impact_create_and_refresh(self):
        source = (ui.APP / "pages/p00017-select-ai-agent.apx").read_text(encoding="utf8")
        css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        setup = """
        const updates = [], data = {models:["first","second"],inventory:[
          {kind:"Tool",name:"LOOKUP",state:"ENABLED",version:"1",
            attrs:{tool_type:"SQL",tool_params:JSON.stringify({profile_name:"REGISTERED"})}}],
          profiles:[
            {name:"REGISTERED",baseName:"REGISTERED",purpose:"SQL",state:"ENABLED",version:"v1",model:"first",consumers:["Tool · LOOKUP","Tool · OTHER"]},
            {name:"INDEX_ONLY",state:"ENABLED",purpose:null,consumers:null},
            {name:"UNSUITABLE",state:"DISABLED",purpose:null,consumers:["Agent · ARCHIVED"]},
            {name:"RETRIEVE",baseName:"RETRIEVE",state:"ENABLED",purpose:"RAG",model:"first"}]};
        window.apex={server:{process:async (name,args)=>{
          if(args.x01==="list") return data;
          if(args.x01!=="apply") throw Error("Unexpected call");
          const request=JSON.parse(args.x02);
          updates.push(request);
          if(request.action==="delete") data.profiles=data.profiles.filter(p=>p.name!==request.name);
          else if(request.action) data.profiles[0].state=request.action==="enable"?"ENABLED":"DISABLED";
          else if(!request.version) data.profiles.push({name:request.name,state:"ENABLED",baseName:"REGISTERED",version:"v2",...request.attributes});
          else data.profiles[0].model=request.attributes.model;
          return {ok:true};
        }}};
        """
        checks = """
        setTimeout(async ()=>{
          try {
            const check=(v,msg)=>{if(!v) throw Error(msg);};
            const get=id=>document.getElementById(id);
            const tick=()=>new Promise(resolve=>setTimeout(resolve,10));
            const panel=get("agent-profiles"), toggle=get("inv-profile-toggle"), rows=get("inv-profile-list");
            const name=get("inv-profile-name"), model=get("inv-profile-model");
            const save=get("inv-profile-save"), dialog=get("agent-unassign");
            check(panel.inert && !toggle.hidden && toggle.getAttribute("aria-expanded")==="false" &&
              toggle.parentElement===document.body && toggle.classList.contains("inv-guide-launcher") &&
              !get("agent-flow").contains(toggle) && !document.querySelector(".inv-framework-nav"),"initial flow");
            toggle.click();
            check(!panel.inert && toggle.hidden && get("agent-flow").offsetHeight && panel.nextElementSibling===get("agent-registry") &&
              toggle.getAttribute("aria-expanded")==="true" && rows.rows.length===3 && rows.rows[1].querySelector("button") &&
              !panel.textContent.includes("INDEX_ONLY") && !panel.textContent.includes("Edit Tool"),"only compatible or referenced profiles above activity");
            const add=get("inv-profile-new"), sql=get("inv-profile-sql"), preview=get("inv-profile-review");
            check(add.querySelector('svg[aria-hidden="true"]') && add.ariaLabel==="Add Profile" &&
              !add.textContent.trim() && add.nextElementSibling===get("inv-profile-close"),"accessible plus next to close");
            const [used,readonly,free]=rows.rows;
            const badge=used.cells[2].querySelector(".inv-history-status");
            check(badge.dataset.state==="ENABLED" && badge.textContent==="Enabled" &&
              getComputedStyle(badge).backgroundColor==="rgb(229, 241, 232)" &&
              readonly.cells[2].textContent==="Disabled" && free.cells[2].textContent==="Enabled","Monitoring status");
            check([...panel.querySelectorAll("th")].map(th=>th.textContent).join("|")==="Name|Model|Status|Action",
              "profile columns without assignment flags");
            for (const row of rows.rows) {
              const action=row.cells[3].querySelector("button");
              check(row.cells.length===4 && action.offsetWidth>=32 && action.offsetHeight===action.offsetWidth &&
                action.querySelector('svg[aria-hidden="true"]') && action.ariaLabel.includes(row.cells[0].textContent),
                "square profile actions with accessible names");
            }
            readonly.querySelector("button").click();
            check(get("inv-profile-dialog").open && get("inv-profile-title").textContent==="View Profile" &&
              sql.hidden && name.value==="UNSUITABLE" && name.readOnly && save.hidden && save.disabled &&
              model.disabled && model.parentElement.hidden && get("inv-profile-base").parentElement.hidden,
              "view read only profile without invented defaults");
            get("inv-profile-cancel").click();
            get("inv-profile-close").click();
            get("inv-query-layout").getAnimations({subtree:true}).forEach(a=>a.finish());
            check(panel.inert && !toggle.hidden && !panel.offsetHeight && toggle.getAttribute("aria-expanded")==="false","collapse profiles");
            toggle.click();
            rows.querySelector("button").click();
            check(get("inv-profile-dialog").open && get("inv-profile-title").textContent==="Edit Profile" &&
                  !save.hidden && save.disabled && !model.disabled && name.readOnly && !get("inv-profile-dialog").textContent.includes("OTHER") &&
                  get("inv-profile-base").parentElement.hidden && !panel.textContent.includes("Purpose"),"edit profile without purpose or impact");
            const remove=used.cells[3].querySelectorAll("button")[1];
            check(remove.ariaLabel==="Delete Profile REGISTERED" && remove.querySelector("svg") &&
              remove.offsetHeight===remove.offsetWidth && readonly.cells[3].querySelectorAll("button").length===1 &&
              !sql.hidden && preview.hidden && !get("inv-profile-delete") && sql.nextElementSibling===get("inv-profile-cancel"),
              "delete is a single accessible action on manageable rows");
            const back=get("inv-profile-cancel"), status=get("inv-profile-status");
            sql.click();
            check(!preview.hidden && preview.querySelector("code").textContent.includes("dbms_cloud_ai.get_definition") &&
              preview.textContent.includes("'REGISTERED'") && preview.textContent.includes("'first'") &&
              !name.offsetWidth && !model.offsetWidth && !status.offsetWidth && !save.offsetWidth &&
              !sql.offsetWidth && back.offsetWidth && get("inv-profile-dismiss").offsetWidth &&
              preview.querySelector("button").textContent==="Copy" && !updates.length,"SQL replaces profile fields and actions");
            back.click();
            model.value="second"; model.dispatchEvent(new Event("change"));
            sql.click();
            check(preview.textContent.includes("dbms_cloud_ai.set_attribute") && preview.textContent.includes("'second'") &&
              !updates.length,"preview model change without applying");
            back.click();
            check(preview.hidden && !preview.childElementCount && model.value==="second" && status.disabled && !updates.length,
              "cancel returns to the profile draft");
            model.value="first"; model.dispatchEvent(new Event("change"));
            back.click();
            remove.click();
            const confirm=dialog.querySelector("[data-confirm]"), close=dialog.querySelector("[data-cancel]");
            const usage=get("agent-usage"), list=usage.querySelector("ul");
            check(dialog.open && confirm.hidden && confirm.disabled && !confirm.getClientRects().length &&
              document.activeElement===close && close.textContent==="Close" && !updates.length &&
              dialog.querySelector("h3").textContent==="Protected profile" && dialog.querySelector("p").textContent.includes("REGISTERED") &&
              list.children.length===2 && list.querySelector(".node-tag").textContent==="Tool" &&
              ["OTHER","LOOKUP"].every(v=>list.textContent.includes(v)),"only Close and real dependencies for a base profile");
            close.click();
            const profile=data.profiles[0], original={...profile};
            profile.baseName="OTHER_BASE";
            profile.consumers=Array.from({length:18},(_,i)=>"Agent · "+"A".repeat(126)+i);
            profile.consumers.push("Tool · <img src=x>");
            remove.click();
            check(dialog.open && dialog.querySelector("h3").textContent==="Profile in use" && !confirm.getClientRects().length &&
              list.querySelector(".node-tag").textContent==="Agent" && !list.querySelector("img") &&
              list.scrollHeight>list.clientHeight && list.scrollWidth<=list.clientWidth+1 &&
              close.getBoundingClientRect().bottom<=innerHeight && !updates.length,"long dependency list stays readable and blocks deletion");
            close.click();
            Object.assign(profile,original);
            used.querySelector("button").click();
            name.value="BYPASS";
            model.value="second"; model.onchange(); save.click();
            check(dialog.open && !updates.length && dialog.textContent.includes("OTHER") && usage.hidden && !list.children.length &&
              !confirm.disabled && confirm.offsetWidth && confirm.textContent==="Save","review shared change without stale deletion state");
            dialog.querySelector("[data-cancel]").click();
            check(!updates.length && model.value==="second","cancel keeps edit");
            save.click(); dialog.querySelector("[data-confirm]").click(); await tick();
            check(updates.length===1 && updates[0].version==="v1" && updates[0].attributes.model==="second" &&
              updates[0].name==="REGISTERED" && updates[0].kind==="Profile","versioned profile update");
            get("inv-profile-new").click();
            check(get("inv-profile-dialog").open && get("inv-profile-title").textContent==="Add Profile" &&
                  !name.readOnly && !name.value && sql.hidden && !get("inv-profile-delete") && !get("inv-profile-base").parentElement.hidden &&
                  get("inv-profile-base").options[0].text==="REGISTERED","new profile uses registered bases");
            name.value="index_only"; name.dispatchEvent(new Event("input"));
            check(save.disabled && get("inv-profile-error").textContent && !get("inv-profile-base").textContent.includes("INDEX_ONLY"),
              "hidden profiles still reserve their names");
            name.value="registered"; name.dispatchEvent(new Event("input"));
            check(save.disabled && get("inv-profile-error").textContent,"reject duplicate profile");
            name.value="a".repeat(140); name.dispatchEvent(new Event("input"));
            check(name.value==="A".repeat(128),"profile name length");
            name.value="2 nuevo perfil"; name.dispatchEvent(new Event("input"));
            get("inv-profile-base").value="SQL"; save.click(); await tick();
            check(!get("inv-profile-dialog").open && rows.rows[3].cells[0].textContent==="NUEVO_PERFIL" && updates.length===2 && !updates[1].version,"new profile available");
            get("inv-profile-close").click(); await tick();
            document.querySelector('[title="Edit LOOKUP"]').click();
            const options=document.querySelectorAll("#agent-fields select")[2];
            check(options.value==="REGISTERED" && !options.textContent.includes("INDEX_ONLY") && options.options[1].disabled && options.options[2].disabled &&
                  !options.options[3].disabled,"new SQL profile usable and RAG blocked");
            options.value="NUEVO_PERFIL"; get("agent-execute").click();
            check(get("agent-review").textContent.includes("NUEVO_PERFIL"),"SQL review uses selected profile");
            get("agent-cancel").click(); get("agent-cancel").click();
            toggle.click();
            const removeNew=rows.rows[3].querySelectorAll("button")[1];
            removeNew.click();
            check(dialog.open && dialog.textContent.includes("NUEVO_PERFIL") && updates.length===2 &&
              usage.hidden && confirm.offsetWidth && confirm.textContent==="Delete" && close.textContent==="Cancel","confirm exact profile");
            dialog.querySelector("[data-cancel]").click();
            check(!dialog.open && !get("inv-profile-dialog").open && updates.length===2,"cancel keeps profile without opening editor");
            removeNew.click(); dialog.querySelector("[data-confirm]").click(); await tick();
            check(rows.rows.length===3 && updates.length===3 && updates[2].action==="delete" &&
              updates[2].version==="v2" && updates[2].name==="NUEVO_PERFIL" && !get("inv-profile-dialog").open,
              "delete only confirmed version and refresh");
            rows.rows[0].querySelector("button").click();
            status.value="DISABLED"; status.onchange();
            check(!save.disabled && model.disabled,"save one change at a time");
            sql.click();
            check(preview.textContent.includes("disable_profile") && !preview.textContent.includes("set_attribute"),"status SQL");
            get("inv-profile-dismiss").click();
            check(dialog.open && confirm.textContent==="Discard","guard profile close with pending status");
            close.click(); back.click(); save.click();
            check(confirm.textContent==="Disable" && list.textContent.includes("LOOKUP") && updates.length===3,"confirm dependency impact");
            close.click(); save.click(); confirm.click(); await tick();
            check(updates[3].action==="disable" && updates[3].version==="v1" && rows.rows[0].cells[2].textContent==="Disabled" &&
              get("agent-flow").textContent.includes("Blocked · Profile disabled · REGISTERED"),"suspended profile stays visible and blocks tool");
            rows.rows[0].querySelector("button").click();
            check(status.value==="DISABLED" && !status.disabled && model.disabled,"reactivate disabled profile");
            status.value="ENABLED"; status.onchange(); save.click(); confirm.click(); await tick();
            check(updates[4].action==="enable" && rows.rows[0].cells[2].textContent==="Enabled" &&
              !get("agent-flow").textContent.includes("Profile disabled"),"reactivation clears warning");
            document.body.dataset.outcome="pass";
          } catch(e) {document.body.dataset.outcome=e.message;}
        },40);
        """
        ui.ApexControlsTest.run_controls(self, ("00017",), setup + script + checks, f"<style>.t-Button {{display:inline-flex}}{css}</style>")

    def test_agent_guide_has_only_sql_steps_and_links_to_chat_controls(self):
        source = (ui.APP / "pages/p00017-select-ai-agent.apx").read_text(encoding="utf8")
        css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        setup = """
        const calls = [];
        window.apex={server:{process:async (name,args)=>{
          calls.push(args.x01);
          return {inventory:[],activeTeam:"Team_A",eligibleTeams:["Team_A"],enabled:"Y"};
        }}};
        """
        checks = """
        setTimeout(()=>{
          try {
            const guide=document.getElementById("inv-query-steps");
            const steps=[...guide.querySelectorAll("details")];
            if (steps.length!==6 || !steps.every((s,i)=>s.querySelector("summary").textContent.startsWith((i+1)+". ") &&
                s.querySelector("pre code"))) throw Error("Expected six numbered SQL checks");
            if (guide.querySelector("textarea,select,#inv-test-step,#inv-team-run") || guide.textContent.includes("Test a team"))
              throw Error("Unexpected team test form");
            steps[1].querySelector("summary").click();
            const link=steps[1].querySelector("a");
            if (!steps[1].open || link?.textContent!=="Chat controls" || !link.getAttribute("href").includes(":12:"))
              throw Error("Missing chat settings in model comparison");
            if (calls.join(",")!=="list") throw Error("Opening the guide should only load inventory");
            document.body.dataset.outcome="pass";
          } catch(e) {document.body.dataset.outcome=e.message;}
        },40);
        """
        ui.ApexControlsTest.run_controls(self, ("00017",), setup + script + checks, f"<style>{css}</style>")
