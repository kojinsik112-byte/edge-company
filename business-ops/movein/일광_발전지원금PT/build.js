// 일광노르웨이숲 발전지원금 PT. 사용: node build.js <출력.pptx> [글꼴]
const P=require("pptxgenjs"),path=require("path"),p=new P();p.defineLayout({name:"W",width:13.333,height:7.5});p.layout="W";
const F=process.argv[3]||"맑은 고딕",IV="F6F2EC",ES="2B2521",BR="8F6A42",GO="D9B98C",MU="6E645B",LN="D8CFC3",WH="FFFFFF";
const I=f=>path.join(__dirname,"img",f);let n=0;
const T=(s,t,x,y,w,h,o={})=>s.addText(t,{x,y,w,h,margin:0,fontFace:F,fontSize:18,color:ES,valign:"top",...o});
const L=(s,x,y,w,c=LN)=>s.addShape("line",{x,y,w,h:0,line:{color:c,width:1}});
const im=(s,f,x,y,w,h)=>s.addImage({path:I(f),x,y,w,h});
function S(note,dark){const s=p.addSlide();n++;s.background={color:dark?ES:IV};s.addNotes(note);if(n>1)T(s,String(n),12.1,6.95,.6,.25,{fontSize:11,align:"right",color:dark?"B8ABA0":MU});return s}
const H=(s,t,x,y,w,o={})=>T(s,t,x,y,w,1.5,{fontSize:38,bold:true,lineSpacingMultiple:1.12,...o});
let s;
s=S("오늘은 한 가지만 말씀드리겠습니다. 발전지원금으로 입주민께 무엇을 해드릴지입니다.");
im(s,"cover.jpg",8.13,0,5.203,7.5);
T(s,"일광노르웨이숲오션포레",.9,.85,6.5,.4,{fontSize:18,color:BR,bold:true});
T(s,"발전지원금,\n입주민 혜택으로\n돌려드리겠습니다",.9,2.05,7,2.9,{fontSize:48,bold:true,lineSpacingMultiple:1.12});
T(s,"입주예정자협의회 미팅  2026. 12. 22",.9,6.1,6.5,.35,{fontSize:16,color:MU});T(s,"㈜엣지컴퍼니  대표 고진식",.9,6.45,6.5,.35,{fontSize:16,color:MU});

s=S("원래 약속드린 혜택은 83만원 상당이었습니다. 지금 102만원 상당으로 업그레이드를 준비하고 있습니다. 구성과 수량은 오늘 협의한 뒤 확정합니다.",1);
T(s,"원래 약속  83만원 상당",.9,.95,8,.5,{fontSize:24,color:"C9BDB1"});
T(s,"102만원",.85,1.6,11.5,2.5,{fontSize:150,bold:true,color:GO,valign:"middle"});
T(s,"세대마다 이만큼 받으시도록 업그레이드를 준비하고 있습니다",.9,4.35,11.5,.6,{fontSize:26,bold:true,color:WH});
L(s,.9,5.45,11.53,"5A4F47");
[["받는 분","박람회 방문 세대"],["계약 조건","없음"],["단지 지원","2,000만원 별도"]].forEach(([a,b],i)=>{const x=.9+i*3.95;T(s,a,x,5.7,3.6,.3,{fontSize:15,color:"C9BDB1"});T(s,b,x,6.03,3.6,.45,{fontSize:21,bold:true,color:WH})});

s=S("전동커튼과 실링팬 중 하나를 고르시면 됩니다. 전동커튼은 직접 다는 셀프형이고 원단은 별도입니다. 실링팬은 설치비가 별도이고 수량이 한정돼 있습니다.");
H(s,"거실에는 하나를 골라 받으세요",.9,.75,8.5);T(s,"35만원 상당",9.2,.83,3.23,.6,{fontSize:26,bold:true,color:BR,align:"right"});
im(s,"curtain.jpg",.9,1.75,5.6,4.0);im(s,"fan.jpg",6.83,1.75,5.6,4.0);
[["전동커튼","레일과 모터 제공. 셀프 설치형, 원단 별도"],["실링팬","아크로 앱으로 제어. 설치 별도, 수량 한정"]].forEach(([a,b],i)=>{const x=.9+i*5.93;T(s,a,x,5.95,5.6,.45,{fontSize:24,bold:true});T(s,b,x,6.42,5.6,.35,{fontSize:16,color:MU})});

s=S("아이방에는 선풍기가 달린 방등을 드립니다. 밝기도 조절되고 앱으로도 켜고 끕니다. 실물을 가져가 직접 보여주세요. 설치는 별도입니다.",1);
s.addImage({path:I("bd.jpg"),x:8.55,y:0,w:3.88,h:6.09});
H(s,"아이방에는\n선풍기 달린 방등을 드립니다",.9,.95,7.3,{color:WH});
T(s,"16만원 상당",.9,2.65,7,.6,{fontSize:26,bold:true,color:GO});
[["하나로 두 가지","조명과 선풍기를 한 자리에"],["밝기 조절","공부할 때는 밝게, 잘 때는 은은하게"],["앱 제어","누워서도 켜고 끄기"]].forEach(([a,b],i)=>{const y=3.75+i*.88;L(s,.9,y,6.9,"5A4F47");T(s,a,.9,y,2.2,.88,{fontSize:19,bold:true,color:WH,valign:"middle"});T(s,b,3.1,y,4.7,.88,{fontSize:18,color:"D9CFC5",valign:"middle"})});
T(s,"아크로 앱 방등 화면. 설치는 별도입니다.",8.55,6.25,3.88,.3,{fontSize:13,color:"C9BDB1"});

s=S("받으신 제품은 모두 아크로 앱에 연결됩니다. 휴대폰으로 직접 시연하세요. 블루투스 방식이라 집 안에서 씁니다. 스위치는 원하시는 분만 별도로 신청합니다.");
im(s,"app.jpg",5.833,0,7.5,7.5);
H(s,"거실부터 아이방까지\n앱 하나로",.9,.95,4.8,{fontSize:34});
["전동커튼","실링팬","방등형 선풍기"].forEach((a,i)=>{const y=3.1+i*.72;L(s,.9,y,4.2);T(s,a,.9,y,4.2,.72,{fontSize:21,bold:true,valign:"middle"})});L(s,.9,5.26,4.2);
T(s,"스위치를 더하면 집 안 조명까지\n같은 앱에서 켜고 끕니다.",.9,5.5,4.5,.8,{fontSize:17,color:MU,lineSpacingMultiple:1.2});

s=S("거실과 아이방 말고도 이만큼 더 드립니다. 상품권은 사용 조건을 함께 안내하세요. 방충망은 원래 거실이었는데 주방, 세탁실, 드레스룸 세 곳으로 바꿔 준비합니다.");
H(s,"그리고 이것도 함께 드립니다",.9,.75,11);
[["20만원","박람회 상품권","입주박람회에서 사용"],["18만원","미세방충망","주방, 세탁실, 드레스룸 무료 시공"],["5만원","도어락 나노코팅","전 세대 시공"],["5만원","사전점검 키트","사전점검 날 바로 쓰는 구성"],["3만원","자석 말발굽","현관문 고정용"],["2년 무료","화재보험","세대당 2년"]].forEach(([a,b,c],i)=>{const x=.9+(i%3)*3.98,y=1.95+Math.floor(i/3)*2.45;L(s,x,y,3.57,BR);T(s,a,x,y+.2,3.57,.8,{fontSize:38,bold:true,color:BR});T(s,b,x,y+1.08,3.57,.42,{fontSize:22,bold:true});T(s,c,x,y+1.53,3.57,.35,{fontSize:16,color:MU})});

s=S("세대 혜택과 별도로 단지 전체에 2,000만원을 씁니다. 1,000만원은 협의회 통장에 거치하고, 1,000만원 상당은 커뮤니티 조명과 실링팬을 바꾸는 데 씁니다.",1);
im(s,"fandark.jpg",6.433,0,6.9,2.991);
H(s,"단지에는\n2,000만원을 더합니다",.9,.95,6,{color:WH});
[["1,000만원","협의회 통장에 거치","입주예정자협의회 명의 통장"],["1,000만원 상당","커뮤니티 업그레이드","조명과 실링팬을 새로 시공"]].forEach(([a,b,c],i)=>{const x=.9+i*5.93;L(s,x,3.75,5.6,GO);T(s,a,x,3.98,5.6,.95,{fontSize:46,bold:true,color:GO});T(s,b,x,5.05,5.6,.45,{fontSize:24,bold:true,color:WH});T(s,c,x,5.55,5.6,.4,{fontSize:17,color:"D9CFC5"})});

s=S("무엇이 바뀌는지 그대로 보여드립니다. 간접조명은 무상에서 빠지고 특가 공동구매로 준비합니다. 질문이 나오기 전에 먼저 말씀하세요.");
H(s,"원래 약속에서 이렇게 바뀝니다",.9,.6,11);
{const b=[{type:"none"},{type:"none"},{type:"solid",pt:1,color:LN},{type:"none"}],c=(t,o={})=>({text:t,options:{fontFace:F,fontSize:17,color:ES,valign:"middle",border:b,margin:[0,.05,0,.05],...o}});
const R=[["전동커튼","28만원","실링팬과 택1, 35만원"],["방등형 선풍기","없음","16만원"],["박람회 상품권","15만원","20만원"],["미세방충망","거실, 20만원","주방·세탁실·드레스룸, 18만원"],["나노코팅·점검 키트·말발굽","금액 없음","13만원"],["간접조명","20만원","특가 공동구매로 준비"],["화재보험","무료","2년 무료"]];
s.addTable([[c("",{color:MU,fontSize:15}),c("원래 약속",{color:MU,fontSize:15}),c("업그레이드 준비 중",{color:BR,fontSize:15,bold:true})],...R.map(r=>[c(r[0],{bold:true}),c(r[1],{color:MU}),c(r[2])]),[c("합계",{bold:true,fontSize:22}),c("83만원",{color:MU,fontSize:22,bold:true}),c("102만원",{color:BR,fontSize:28,bold:true})]],{x:.9,y:1.5,w:11.53,colW:[4.3,2.9,4.33],rowH:[.45,.56,.56,.56,.56,.56,.56,.56,.75]})}

s=S("오늘 이 네 가지만 정해주시면 바로 준비에 들어가겠습니다. 발전지원금 총액을 물으면 숫자로 바로 답하지 말고 협의회와 투명하게 약정하겠다고 답하세요.",1);
H(s,"오늘 함께 정해주세요",.9,.75,11,{color:WH});
["세대 혜택 구성을 이대로 확정할지","전동커튼과 실링팬 선택을 언제까지 받을지","혜택을 박람회에서 드릴지, 입주 후 시공할지","커뮤니티 어느 공간부터 바꿀지"].forEach((a,i)=>{const y=1.95+i*.98;L(s,.9,y,11.53,"5A4F47");T(s,String(i+1),.9,y,.8,.98,{fontSize:30,bold:true,color:GO,valign:"middle"});T(s,a,1.8,y,10.6,.98,{fontSize:24,bold:true,color:WH,valign:"middle"})});L(s,.9,5.87,11.53,"5A4F47");
T(s,"㈜엣지컴퍼니  대표 고진식  010-3345-6107",.9,6.4,9,.4,{fontSize:17,color:"D9CFC5"});
s=S("발전지원금 혜택과는 별개로, 원하시는 분만 신청하는 공동구매도 준비합니다. 숨김 슬라이드입니다. 공동구매 질문이 나올 때만 여세요. 휴젠뜨 판매가는 확정 후 안내합니다.");
H(s,"더 필요하신 분께는\n공동구매를 열어드립니다",.9,.75,6.4,{fontSize:34});
im(s,"hz.jpg",7.43,0,5.903,4.424);
T(s,"휴젠뜨",7.43,4.65,5,.45,{fontSize:24,bold:true});T(s,"영주자이 763세대 중 340세대가 선택했습니다",7.43,5.12,5.3,.4,{fontSize:17,color:MU});T(s,"본사 협의 공동구매가, 시공 포함",7.43,5.5,5.3,.4,{fontSize:17,color:MU});
[["사각 싱크볼","70만원 상당","45만원","설치 포함"],["방등형 선풍기 추가","16만원대","9만 9천원","설치 별도"],["전동커튼 추가","35만원","14만 9천원","셀프형"],["실링팬 추가","35만원","17만 9천원","설치 별도"]].forEach(([a,o,b,c],i)=>{const y=2.6+i*.95;L(s,.9,y,6);T(s,a,.9,y+.16,3,.35,{fontSize:18,bold:true});T(s,o+", "+c,.9,y+.52,3,.3,{fontSize:14,color:MU});T(s,b,3.7,y,3.2,.95,{fontSize:25,bold:true,color:BR,align:"right",valign:"middle"})});

s.hidden=true;
p.writeFile({fileName:process.argv[2]}).then(()=>console.log(n));
