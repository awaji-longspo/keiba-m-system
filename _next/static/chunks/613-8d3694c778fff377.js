"use strict";(self.webpackChunk_N_E=self.webpackChunk_N_E||[]).push([[613],{5964:function(e,t,n){n.d(t,{default:function(){return u}});var r=n(2265);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i=function(){for(var e=arguments.length,t=Array(e),n=0;n<e;n++)t[n]=arguments[n];let r=new Set;for(let e of t)if("string"==typeof e)for(let t of e.split(/\s+/))t&&r.add(t);return[...r].join(" ")},o={xmlns:"http://www.w3.org/2000/svg",width:24,height:24,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor","stroke-width":2,"stroke-linecap":"round","stroke-linejoin":"round"},l=e=>{if(null==e||"object"!=typeof e)return!1;for(let t in e)if(Object.prototype.hasOwnProperty.call(e,t)&&(t.startsWith("aria-")||"role"===t||"title"===t)&&null!=e[t])return!0;return!1},a=(0,r.createContext)({}),d=()=>(0,r.useContext)(a),u=(0,r.forwardRef)((e,t)=>{var n,a,u;let{color:s,size:h,width:c,height:f,strokeWidth:v,absoluteStrokeWidth:k,nonScalingStroke:p,className:m="",children:y,iconNode:w=[],icon:g={node:w,aliases:[],size:24},...z}=e,{size:Z=24,strokeWidth:b=2,absoluteStrokeWidth:M=!1,nonScalingStroke:N=!1,color:j="currentColor",className:x=""}=null!==(n=d())&&void 0!==n?n:{},A=!!y||l(z),[C,S,W=[]]=/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */function(e){let t=arguments.length>1&&void 0!==arguments[1]?arguments[1]:{};return function(e){var t,n,r,l,a,d,u,s,h,c,f,v,k,p,m;let y=arguments.length>1&&void 0!==arguments[1]?arguments[1]:{},w=null!==(r=y.attributeNames)&&void 0!==r?r:{},g=e=>{var t;return null!==(t=w[e])&&void 0!==t?t:e},z=null!==(a=null!==(l=e.size)&&void 0!==l?l:e.width)&&void 0!==a?a:o.width,Z=null!==(u=null!==(d=e.size)&&void 0!==d?d:e.height)&&void 0!==u?u:o.height,b=null!==(s=null===(t=e.aliases)||void 0===t?void 0:t.filter(e=>"string"==typeof e&&""!==e.trim()).map(e=>"lucide-".concat(e)))&&void 0!==s?s:[],M=[...e.name?["lucide-".concat(e.name)]:[],...b],N=null!==(h=null===(n=y.className)||void 0===n?void 0:n.split(" ").filter(Boolean))&&void 0!==h?h:[],j=!1===y.includeDefaultClasses?i(...N):i("lucide",...M,...N),x=y.absoluteStrokeWidth?Number(null!==(c=y.strokeWidth)&&void 0!==c?c:o["stroke-width"])*Number(null!==(v=null!==(f=e.size)&&void 0!==f?f:e.width)&&void 0!==v?v:o.width)/Number(null!==(p=null!==(k=y.size)&&void 0!==k?k:y.width)&&void 0!==p?p:o.width):null!==(m=y.strokeWidth)&&void 0!==m?m:o["stroke-width"];return["svg",{...Object.entries(o).reduce((e,t)=>{let[n,r]=t;return e[g(n)]=r,e},{}),..."color"in y&&y.color&&{[g("stroke")]:y.color},..."size"in y&&null!=y.size&&{[g("width")]:y.size,[g("height")]:y.size},..."width"in y&&null!=y.width&&{[g("width")]:y.width},..."height"in y&&null!=y.height&&{[g("height")]:y.height},[g("stroke-width")]:x,...j&&{[g("class")]:j},[g("viewBox")]:"0 0 ".concat(z," ").concat(Z),...!1===y.hasA11yProp?{[g("aria-hidden")]:"true"}:{},..."attributes"in y&&y.attributes},e.node.map(e=>{let[t,n,r]=e,i=y.nonScalingStroke?{[g("vector-effect")]:"non-scaling-stroke",...n}:n;return r?[t,i,r]:[t,i]})]}(e,{...t,attributeNames:{...t.attributeNames,class:"className","stroke-width":"strokeWidth","stroke-linecap":"strokeLinecap","stroke-linejoin":"strokeLinejoin","vector-effect":"vectorEffect"}})}(g,{color:null!=s?s:j,width:null!==(a=null!=c?c:h)&&void 0!==a?a:Z,height:null!==(u=null!=f?f:h)&&void 0!==u?u:Z,strokeWidth:null!=v?v:b,absoluteStrokeWidth:null!=k?k:M,nonScalingStroke:null!=p?p:N,className:i(x,m),hasA11yProp:A,attributes:z});return(0,r.createElement)(C,{ref:t,...S},[...W.map(e=>{let[t,n]=e;return(0,r.createElement)(t,n)}),...Array.isArray(y)?y:[y]])})},1932:function(e,t,n){n.d(t,{Z:function(){return d}});var r=n(2265);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i=e=>{var t;return(null!==(t=e.match(/\d+[xX]\d+|[A-Z]?[a-z]+|[A-Z]|\d+/g))&&void 0!==t?t:[]).join("-").toLowerCase()},o=e=>{let t="",n=!1;for(let r of e){if("-"===r||"_"===r||r<=" "){n=t.length>0;continue}0===t.length?t+=r.toLowerCase():t+=n?r.toUpperCase():r,n=!1}return t},l=e=>{let t=o(e);return t.charAt(0).toUpperCase()+t.slice(1)};var a=n(5964);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */function d(e){let t=arguments.length>1&&void 0!==arguments[1]?arguments[1]:[],n=arguments.length>2&&void 0!==arguments[2]?arguments[2]:[],o="string"==typeof e?/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */function(e,t){let n=arguments.length>2&&void 0!==arguments[2]?arguments[2]:[];if(null==t)throw Error("[lucide]: iconNode is required when icon name is used");return{name:i(e),size:24,node:t,...n.length>0?{aliases:n}:{}}}(e,t,n):e,d=(0,r.forwardRef)((e,t)=>{let{className:n,...i}=e;return(0,r.createElement)(a.default,{ref:t,icon:o,className:n,...i})});return o.name&&(d.displayName=l(o.name)),d}},9803:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"activity",size:24,node:[["path",{d:"M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2",key:"169zse"}]]};i.node;let o=(0,r.Z)(i)},7499:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"arrow-up-down",size:24,node:[["path",{d:"m21 16-4 4-4-4",key:"f6ql7i"}],["path",{d:"M17 20V4",key:"1ejh1v"}],["path",{d:"m3 8 4-4 4 4",key:"11wl7u"}],["path",{d:"M7 4v16",key:"1glfcx"}]]};i.node;let o=(0,r.Z)(i)},4602:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"chevron-down",size:24,node:[["path",{d:"m6 9 6 6 6-6",key:"qrunsl"}]]};i.node;let o=(0,r.Z)(i)},9482:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"chevron-up",size:24,node:[["path",{d:"m18 15-6-6-6 6",key:"153udz"}]]};i.node;let o=(0,r.Z)(i)},4544:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"compass",size:24,node:[["circle",{cx:"12",cy:"12",r:"10",key:"1mglay"}],["path",{d:"m16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5.411a2 2 0 0 1 1.265-1.265z",key:"9ktpf1"}]]};i.node;let o=(0,r.Z)(i)},2424:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"file-spreadsheet",size:24,node:[["path",{d:"M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z",key:"1oefj6"}],["path",{d:"M14 2v5a1 1 0 0 0 1 1h5",key:"wfsgrz"}],["path",{d:"M8 13h2",key:"yr2amv"}],["path",{d:"M14 13h2",key:"un5t4a"}],["path",{d:"M8 17h2",key:"2yhykz"}],["path",{d:"M14 17h2",key:"10kma7"}]]};i.node;let o=(0,r.Z)(i)},2291:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"gauge",size:24,node:[["path",{d:"m12 14 4-4",key:"9kzdfg"}],["path",{d:"M3.34 19a10 10 0 1 1 17.32 0",key:"19p75a"}]]};i.node;let o=(0,r.Z)(i)},5274:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"rotate-ccw-clock",size:24,node:[["path",{d:"M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8",key:"1357e3"}],["path",{d:"M3 3v5h5",key:"1xhq8a"}],["path",{d:"M12 7v5l4 2",key:"1fdv2h"}]],aliases:["history"]};i.node;let o=(0,r.Z)(i)},8847:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"triangle-exclamation-point",size:24,node:[["path",{d:"m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3",key:"wmoenq"}],["path",{d:"M12 9v4",key:"juzpu7"}],["path",{d:"M12 17h.01",key:"p32p05"}]],aliases:["alert-triangle","triangle-alert"]};i.node;let o=(0,r.Z)(i)},8712:function(e,t,n){n.d(t,{Z:function(){return o}});var r=n(1932);/**
 * @license lucide-react v1.77.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */let i={name:"user-check",size:24,node:[["path",{d:"m16 11 2 2 4-4",key:"9rsbq5"}],["path",{d:"M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2",key:"1yyitq"}],["circle",{cx:"9",cy:"7",r:"4",key:"nufk8"}]]};i.node;let o=(0,r.Z)(i)}}]);