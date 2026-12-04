<#--
Macro: box
Parameters:
- titleParams (string, optional): attributes of the title.
- params (string, optional): additional parameters.
- attrs (hash, optional): additional HTML attributes as name/value pairs.
-->
<#macro box title='' titleParams='' class='' params='' attrs={} deprecated...>
<div<@commonAttrs class=class params=params attrs=attrs />>
	<h2<#if titleParams?has_content> ${titleParams?no_esc}</#if>>${title}</h2>
	<#nested>
</div>
</#macro>
<#macro field name additionalParameters='' attrs={}>
<input name="${name}" ${additionalParameters?no_esc}<@commonAttrs attrs=attrs />>
</#macro>
<#macro link href labelParams='' params=''>
<a href="${href}" ${params}><span ${labelParams!}>x</span></a>
</#macro>
<#macro badge label badgeParams='' params=''>
<#local all = params + ' role="status"' />
<span ${all?no_esc} data-x="${badgeParams}">${label}</span>
</#macro>
<#macro list attrs={}>
<ul<#if attrs?has_content> data-n="${attrs?size}"</#if>></ul>
</#macro>
<#macro done params={}>
<p<@commonAttrs params=params />></p>
</#macro>
<#macro other params='' attrs={}>
<@box params=extraParams attrs=attrs />
</#macro>
<#macro group label params={}>
<@box params=params attrs={'role': 'group'} />
<@box attrs={'role': 'note', 'aria-label': label} />
<@box attrs={'role': 'note'} + extra />
</#macro>
<#--
- params - string - optional - extra HTML attributes of the wrapper
- attrs - map - optional - extra HTML attributes
-->
<#macro wrapper params={}>
<div<@commonAttrs params=params />></div>
</#macro>
