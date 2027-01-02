"""FRED 圖表頁的擴充序列（約 520 條）：每天抓一次、依分類分檔，前端點到才載入。
核心序列（每輪更新）在 fred_catalog.py。格式：每行「代號|中文名稱|單位」，[ ] 為分類。
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import fetchers

_LISTS = """
[利率]
FEDTARMD|聯準會點陣圖：年底利率中位數|%
THREEFYTP2|2 年期美債期限溢酬（Kim-Wright）|%
DTB3|3 個月國庫券（次級市場）|%
DTB6|6 個月國庫券（次級市場）|%
DTB1YR|1 年國庫券（次級市場）|%
DGS3|美債 3 年|%
DFII5|5 年期實質殖利率（TIPS）|%
DFII7|7 年期實質殖利率（TIPS）|%
DFII20|20 年期實質殖利率（TIPS）|%
DFII30|30 年期實質殖利率（TIPS）|%
THREEFYTP10|10 年期美債期限溢酬（Kim-Wright）|%
T10YFF|10Y − 聯邦資金利率|%
T5YFF|5Y − 聯邦資金利率|%
OBFR|隔夜銀行融資利率 OBFR|%
SOFR30DAYAVG|SOFR 30 日平均|%
SOFR90DAYAVG|SOFR 90 日平均|%
SOFR99|SOFR 第 99 百分位|%
SOFRVOL|SOFR 成交量|十億美元
TGCRRATE|三方一般擔保品利率 TGCR|%
DCPF3M|3 個月金融商業本票|%
DCPN3M|3 個月非金融商業本票|%
MORTGAGE15US|15 年房貸利率|%
OBMMIC30YF|30 年房貸利率（Optimal Blue 日資料）|%
TERMCBCCALLNS|信用卡利率|%
TERMCBAUTO48NS|48 個月新車貸款利率|%
[通膨]
EXPINF5YR|5 年期預期通膨（克里夫蘭 Fed）|%
EXPINF2YR|2 年期預期通膨（克里夫蘭 Fed）|%
CPIUFDSL|CPI：食品|指數
CUSR0000SAF11|CPI：在家飲食|指數
CUSR0000SEFV|CPI：外食|指數
CPIENGSL|CPI：能源|指數
CUSR0000SETB01|CPI：汽油|指數
CUSR0000SEHF01|CPI：電力|指數
CUSR0000SAH1|CPI：居住|指數
CUSR0000SEHA|CPI：房租|指數
CUSR0000SEHC|CPI：業主等價租金|指數
CUSR0000SACL1E|CPI：核心商品|指數
CUSR0000SASLE|CPI：核心服務|指數
CUSR0000SETA01|CPI：新車|指數
CUSR0000SETA02|CPI：二手車|指數
CUSR0000SETG01|CPI：機票|指數
CPIMEDSL|CPI：醫療|指數
CPITRNSL|CPI：交通|指數
CPIAPPSL|CPI：服飾|指數
MEDCPIM158SFRBCLE|中位數 CPI（克里夫蘭 Fed，月增年率）|%
TRMMEANCPIM158SFRBCLE|截尾平均 CPI（克里夫蘭 Fed，月增年率）|%
CORESTICKM159SFRBATL|黏性核心 CPI 年增率（亞特蘭大 Fed）|%
FLEXCPIM159SFRBATL|彈性 CPI 年增率（亞特蘭大 Fed）|%
PCETRIM12M159SFRBDAL|截尾平均 PCE 年增率（達拉斯 Fed）|%
PPIACO|PPI：全部商品|指數
PPIFES|PPI：核心最終需求（不含食品能源）|指數
WPSFD4131|PPI：核心完成品|指數
IR|進口物價指數|指數
IQ|出口物價指數|指數
GDPDEF|GDP 平減指數|指數
EXPINF1YR|1 年期預期通膨（克里夫蘭 Fed）|%
EXPINF10YR|10 年期預期通膨（克里夫蘭 Fed）|%
APU0000708111|雞蛋均價（每打）|美元
APU0000703112|牛絞肉均價（每磅）|美元
APU0000709112|牛奶均價（每加侖）|美元
APU0000717311|咖啡均價（每磅）|美元
APU000072610|電價（每度）|美元
[就業]
UNEMPLOY|失業人數|千人
IC4WSA|初領失業金 4 週平均|人
UEMPMEAN|平均失業週數|週
UEMP27OV|失業 27 週以上人數|千人
U1RATE|U-1 失業率（15 週以上）|%
U2RATE|U-2 失業率（失去工作者）|%
LNS14000024|失業率：20 歲以上|%
LNS14024887|失業率：16–24 歲|%
LNS14000003|失業率：白人|%
LNS14000006|失業率：非裔|%
LNS14000009|失業率：西裔|%
LNS14027662|失業率：大學以上|%
LNS14027660|失業率：高中畢業|%
LNS11300060|勞參率：25–54 歲|%
LNS12300060|就業人口比：25–54 歲|%
LNS12032194|因經濟因素兼職人數|千人
CE16OV|就業人數（家庭調查）|千人
CLF16OV|勞動力人數|千人
JTSJOR|JOLTS 職缺率|%
JTSHIL|JOLTS 新聘人數|千人
JTSHIR|JOLTS 新聘率|%
JTSQUL|JOLTS 自願離職人數|千人
JTSQUR|JOLTS 自願離職率|%
JTSLDL|JOLTS 裁員人數|千人
JTSLDR|JOLTS 裁員率|%
ADPMNUSNERSA|ADP 民間就業人數|人
AWHAETP|民間平均每週工時|小時
AWHMAN|製造業平均每週工時|小時
AWOTMAN|製造業平均加班工時|小時
AHETPI|平均時薪：生產與非主管職|美元
ECIALLCIV|僱用成本指數 ECI|指數
FRBATLWGT3MMAUMHWGO|亞特蘭大 Fed 薪資追蹤（3 個月平均）|%
OPHNFB|非農勞動生產力|指數
ULCNFB|非農單位勞動成本|指數
COMPRNFB|非農每小時實質報酬|指數
[產業就業]
USPRIV|民間就業|千人
USGOVT|政府就業|千人
CES9091000001|聯邦政府就業|千人
USGOOD|商品生產業就業|千人
MANEMP|製造業就業|千人
DMANEMP|耐久財製造業就業|千人
USCONS|營建業就業|千人
USMINE|採礦伐木業就業|千人
SRVPRD|服務業就業|千人
USTPU|貿易運輸公用事業就業|千人
USTRADE|零售業就業|千人
USWTRADE|批發業就業|千人
CES4300000001|運輸倉儲業就業|千人
USINFO|資訊業就業|千人
USFIRE|金融業就業|千人
USPBS|專業與商業服務就業|千人
TEMPHELPS|臨時人力服務就業|千人
USEHS|教育與醫療就業|千人
CES6562000001|醫療與社會救助就業|千人
USLAH|休閒旅宿業就業|千人
CES7072200001|餐飲業就業|千人
CES6054150001|電腦系統設計服務就業|千人
CES3133440001|半導體與電子元件業就業|千人
[成長]
PCECC96|實質個人消費支出（季）|十億美元
GPDIC1|實質民間投資|十億美元
PNFI|非住宅固定投資|十億美元
PRFI|住宅固定投資|十億美元
GCEC1|實質政府支出與投資|十億美元
EXPGSC1|實質出口|十億美元
IMPGSC1|實質進口|十億美元
NETEXC|實質淨出口|十億美元
GDPPOT|潛在實質 GDP（CBO）|十億美元
A939RX0Q048SBEA|人均實質 GDP|美元
A261RL1Q225SBEA|實質國內所得 GDI 季增年率|%
PB0000031Q225SBEA|民間國內最終銷售 季增年率|%
DPCERY2Q224SBEA|GDP 貢獻：個人消費|百分點
A006RY2Q224SBEA|GDP 貢獻：民間投資|百分點
A019RY2Q224SBEA|GDP 貢獻：淨出口|百分點
A822RY2Q224SBEA|GDP 貢獻：政府|百分點
CP|企業稅後獲利|十億美元
CPROFIT|企業獲利（含存貨與折舊調整）|十億美元
PCEC96|實質個人消費支出（月）|十億美元
PCEDG|耐久財消費|十億美元
PCEND|非耐久財消費|十億美元
PCES|服務消費|十億美元
DSPIC96|實質可支配所得|十億美元
W875RX1|實質個人所得（不含移轉收入）|十億美元
WEI|每週經濟指數 WEI|指數
CFNAIMA3|芝加哥 Fed 全國活動指數 3 個月平均|指數
RECPROUSM156N|衰退機率（平滑）|%
JHDUSRGDPBR|衰退期間（GDP 推估，1＝衰退）|
SAHMCURRENT|薩姆規則（修正後資料）|%
[生產製造]
IPMAN|工業生產：製造業|指數
IPMINE|工業生產：礦業|指數
IPUTIL|工業生產：公用事業|指數
IPCONGD|工業生產：消費品|指數
IPBUSEQ|工業生產：商業設備|指數
IPMAT|工業生產：原材料|指數
IPG3344S|工業生產：半導體與電子元件|指數
IPG334S|工業生產：電腦與電子產品|指數
IPG3361T3S|工業生產：汽車與零件|指數
IPG336411T3S|工業生產：航太|指數
MCUMFN|產能利用率：製造業|%
CAPUTLG3344S|產能利用率：半導體與電子元件|%
CAPG3344S|產能：半導體與電子元件|指數
AMTMNO|製造業新訂單|百萬美元
NEWORDER|核心資本財新訂單|百萬美元
ANXAVS|核心資本財出貨|百萬美元
ADXTNO|耐久財訂單（不含運輸）|百萬美元
A34SNO|電腦與電子產品新訂單|百萬美元
AMTMUO|製造業未完成訂單|百萬美元
AMTMTI|製造業存貨|百萬美元
BUSINV|企業總存貨|百萬美元
ISRATIO|企業存貨銷售比|倍
MNFCTRIRSA|製造業存貨銷售比|倍
RETAILIRSA|零售業存貨銷售比|倍
GACDISA066MSFRBNY|紐約 Fed 製造業指數（Empire）|指數
GACDFSA066MSFRBPHI|費城 Fed 製造業指數|指數
BACTSAMFRBDAL|達拉斯 Fed 製造業指數|指數
PCU334413334413|PPI：半導體製造|指數
PCU334111334111|PPI：電腦製造|指數
PCU518210518210|PPI：資料處理與代管服務|指數
TTLCONS|營建支出總額|百萬美元
TLMFGCONS|營建支出：製造業廠房|百萬美元
TLPWRCONS|營建支出：電力|百萬美元
TLOFCONS|營建支出：辦公室（含資料中心）|百萬美元
Y033RC1Q027SBEA|設備投資|十億美元
Y001RC1Q027SBEA|智慧財產投資|十億美元
B985RC1Q027SBEA|軟體投資|十億美元
Y006RC1Q027SBEA|研發投資|十億美元
A679RC1Q027SBEA|資訊處理設備與軟體投資|十億美元
B935RC1Q027SBEA|電腦與周邊設備投資|十億美元
[零售消費]
RSXFS|零售銷售（不含餐飲）|百萬美元
RRSFS|實質零售銷售|百萬美元
RSFSXMV|零售銷售（不含汽車）|百萬美元
MARTSSM44W72USS|零售銷售（不含汽車與加油站）|百萬美元
RSMVPD|零售：汽車與零件|百萬美元
RSGASS|零售：加油站|百萬美元
RSFSDP|零售：餐飲|百萬美元
RSNSR|零售：無店面（電商）|百萬美元
RSGMS|零售：綜合商品|百萬美元
RSEAS|零售：電子與家電|百萬美元
RSBMGESD|零售：建材園藝|百萬美元
RSCCAS|零售：服飾|百萬美元
RSHPCS|零售：健康與個人護理|百萬美元
RSDBS|零售：食品飲料|百萬美元
ECOMSA|電商銷售額|百萬美元
ECOMPCTSA|電商占零售比重|%
TOTALSA|汽車銷售（年化）|百萬輛
LAUTOSA|轎車銷售（年化）|百萬輛
LTRUCKSA|輕型卡車銷售（年化）|百萬輛
HTRUCKSSA|重型卡車銷售（年化）|千輛
[房市]
HOUST1F|新屋開工：獨棟|千戶
HOUST5F|新屋開工：5 戶以上|千戶
PERMIT1|建築許可：獨棟|千戶
COMPUTSA|新屋完工|千戶
UNDCONTSA|興建中住宅|千戶
MSACSR|新屋庫存去化月數|月
HOSINVUSM495N|成屋庫存|戶
HOSSUPUSM673N|成屋庫存去化月數|月
HOSMEDUSM052N|成屋銷售中位價|美元
FIXHAI|房屋可負擔指數|指數
ACTLISCOUUS|在售房源數（Realtor.com）|戶
MEDLISPRIUS|掛牌中位價（Realtor.com）|美元
MEDDAYONMARUS|掛牌天數中位數（Realtor.com）|天
USSTHPI|FHFA 全國房價指數|指數
SPCS20RSA|Case-Shiller 20 城房價指數|指數
NYXRSA|Case-Shiller：紐約|指數
LXXRSA|Case-Shiller：洛杉磯|指數
SFXRSA|Case-Shiller：舊金山|指數
SEXRSA|Case-Shiller：西雅圖|指數
SDXRSA|Case-Shiller：聖地牙哥|指數
MIXRSA|Case-Shiller：邁阿密|指數
CHXRSA|Case-Shiller：芝加哥|指數
BOXRSA|Case-Shiller：波士頓|指數
DAXRSA|Case-Shiller：達拉斯|指數
PHXRSA|Case-Shiller：鳳凰城|指數
RRVRUSQ156N|出租空屋率|%
RHORUSQ156N|自有住宅率|%
TLRESCONS|營建支出：住宅|百萬美元
[信心]
ANFCI|芝加哥 Fed 調整後金融條件指數|指數
NFCICREDIT|NFCI：信用分項|指數
NFCILEVERAGE|NFCI：槓桿分項|指數
NFCIRISK|NFCI：風險分項|指數
KCFSI|堪薩斯 Fed 金融壓力指數|指數
USEPUINDXD|美國經濟政策不確定性指數（日）|指數
GEPUCURRENT|全球經濟政策不確定性指數|指數
EMVOVERALLEMV|股市波動追蹤指數 EMV|指數
WLEMUINDXD|股市相關經濟不確定性指數|指數
[流動性]
M1SL|M1 貨幣供給|十億美元
M2REAL|實質 M2|十億美元
M2V|M2 流通速度|倍
TOTRESNS|銀行體系總準備金|十億美元
TREAST|Fed 持有美債|百萬美元
WSHOMCB|Fed 持有 MBS|百萬美元
WLCFLPCL|貼現窗口一級信用|百萬美元
SWPT|央行美元流動性交換|百萬美元
WLRRAL|Fed 附賣回餘額（含外國官方）|百萬美元
WLRRAFOIAL|Fed 附賣回：外國官方|百萬美元
DPSACBW027SBOG|商業銀行存款|十億美元
MMMFFAQ027S|貨幣市場基金資產|百萬美元
RMFSL|零售貨幣市場基金|十億美元
[信用]
BAMLH0A1HYBB|BB 級高收益債 OAS|%
BAMLH0A2HYB|B 級高收益債 OAS|%
BAMLC0A1CAAA|AAA 級公司債 OAS|%
BAMLC0A2CAA|AA 級公司債 OAS|%
BAMLC0A3CA|A 級公司債 OAS|%
BAMLC0A4CBBB|BBB 級公司債 OAS|%
BAMLH0A0HYM2EY|高收益債有效殖利率|%
BAMLC0A0CMEY|投資級債有效殖利率|%
BAMLC0A4CBBBEY|BBB 級債有效殖利率|%
BAMLHE00EHYIOAS|歐洲高收益債 OAS|%
BAMLEMCBPIOAS|新興市場公司債 OAS|%
BAMLEMHBHYCRPIOAS|新興市場高收益公司債 OAS|%
DAAA|Moody's Aaa 公司債殖利率|%
DBAA|Moody's Baa 公司債殖利率|%
DRCCLACBS|信用卡逾期率|%
DRCLACBS|消費貸款逾期率|%
DRSFRMACBS|房貸逾期率|%
DRCRELEXFACBS|商業不動產貸款逾期率|%
DRBLACBS|工商貸款逾期率|%
CORCCACBS|信用卡沖銷率|%
CORBLACBS|工商貸款沖銷率|%
TOTALSL|消費信貸總額|百萬美元
REVOLSL|循環信貸（信用卡）|百萬美元
NONREVSL|非循環信貸（車貸學貸）|百萬美元
BUSLOANS|工商貸款|十億美元
CREACBW027SBOG|商業不動產貸款|十億美元
RREACBW027SBOG|住宅不動產貸款|十億美元
CONSUMER|銀行消費貸款|十億美元
TOTLL|銀行放款與租賃總額|十億美元
DRTSCLCC|銀行緊縮信用卡放款比例（SLOOS）|%
DRTSCIS|銀行緊縮小型企業放款比例（SLOOS）|%
TDSP|家庭債務償付比率|%
CDSP|消費債務償付比率|%
[市場]
NASDAQ100|那斯達克 100|點
NIKKEI225|日經 225|點
NASDAQASOX|PHLX 美國 AI 半導體指數|點
VXNCLS|那斯達克 100 波動率 VXN|
RVXCLS|羅素 2000 波動率 RVX|
VXVCLS|S&P 500 三個月波動率 VXV|
VXEEMCLS|新興市場 ETF 波動率|
GVZCLS|黃金 ETF 波動率 GVZ|
OVXCLS|原油 ETF 波動率 OVX|
CBBTCUSD|比特幣（Coinbase）|美元
CBETHUSD|以太幣（Coinbase）|美元
NCBEILQ027S|美國非金融企業股權市值|百萬美元
[匯率]
DTWEXAFEGS|美元指數：先進經濟體|指數
DTWEXEMEGS|美元指數：新興市場|指數
DEXUSUK|美元 / 英鎊|USD
DEXUSAL|美元 / 澳幣|USD
DEXUSNZ|美元 / 紐幣|USD
DEXCAUS|加幣 / 美元|CAD
DEXSZUS|瑞士法郎 / 美元|CHF
DEXSDUS|瑞典克朗 / 美元|SEK
DEXNOUS|挪威克朗 / 美元|NOK
DEXHKUS|港幣 / 美元|HKD
DEXSIUS|新加坡幣 / 美元|SGD
DEXTHUS|泰銖 / 美元|THB
DEXMAUS|馬來西亞令吉 / 美元|MYR
DEXINUS|印度盧比 / 美元|INR
DEXMXUS|墨西哥披索 / 美元|MXN
DEXBZUS|巴西里爾 / 美元|BRL
DEXSFUS|南非蘭特 / 美元|ZAR
RBTWBIS|台灣實質有效匯率（BIS）|指數
RBUSBIS|美國實質有效匯率（BIS）|指數
RBJPBIS|日本實質有效匯率（BIS）|指數
RBKRBIS|韓國實質有效匯率（BIS）|指數
RBCNBIS|中國實質有效匯率（BIS）|指數
RBXMBIS|歐元區實質有效匯率（BIS）|指數
[商品]
PALLFNFINDEXM|IMF 全商品價格指數|指數
PNRGINDEXM|IMF 能源價格指數|指數
PFOODINDEXM|IMF 食品價格指數|指數
PMETAINDEXM|IMF 金屬價格指數|指數
PALUMUSDM|鋁價|美元
PNICKUSDM|鎳價|美元
PZINCUSDM|鋅價|美元
PTINUSDM|錫價|美元
PIORECRUSDM|鐵礦砂|美元
PURANUSDM|鈾價|美元
PCOALAUUSDM|澳洲煤炭|美元
PNGASEUUSDM|歐洲天然氣|美元
PNGASJPUSDM|亞洲液化天然氣|美元
PWHEAMTUSDM|小麥|美元
PMAIZMTUSDM|玉米|美元
PSOYBUSDM|黃豆|美元
PCOFFOTMUSDM|咖啡（阿拉比卡）|美分
PCOCOUSDM|可可|美元
PSUGAISAUSDM|糖|美分
PCOTTINDUSDM|棉花|美分
PRUBBUSDM|橡膠|美分
PBEEFUSDM|牛肉|美分
GASDESW|美國柴油零售價|美元
DJFUELUSGULF|航空燃油（美灣）|美元
[財政]
WMTSECL1|紐約聯準會替外國官方保管的美債|百萬美元
MTSDS133FMS|聯邦月度盈餘 / 赤字|百萬美元
MTSR133FMS|聯邦月度收入|百萬美元
MTSO133FMS|聯邦月度支出|百萬美元
A091RC1Q027SBEA|聯邦利息支出|十億美元
FYOIGDA188S|聯邦利息支出占 GDP|%
FYFSGDA188S|聯邦赤字占 GDP|%
FGEXPND|聯邦政府支出（季）|十億美元
FGRECPT|聯邦政府收入（季）|十億美元
FYGFGDQ188S|公眾持有聯邦債務占 GDP|%
FDHBFIN|外國持有美國聯邦債務|十億美元
FDHBFRBN|Fed 持有聯邦債務|十億美元
B235RC1Q027SBEA|關稅收入|十億美元
[貿易]
BOPGSTB|美國貿易餘額（商品與服務）|百萬美元
BOPTEXP|美國出口（商品與服務）|百萬美元
BOPTIMP|美國進口（商品與服務）|百萬美元
BOPGTB|美國商品貿易餘額|百萬美元
BOPSTB|美國服務貿易餘額|百萬美元
IMPCH|美國自中國進口|百萬美元
EXPCH|美國對中國出口|百萬美元
IMPMX|美國自墨西哥進口|百萬美元
IMPCA|美國自加拿大進口|百萬美元
IMPJP|美國自日本進口|百萬美元
IMPKR|美國自韓國進口|百萬美元
IMPGE|美國自德國進口|百萬美元
IMP5830|美國自台灣進口|百萬美元
EXP5830|美國對台灣出口|百萬美元
IMP5520|美國自越南進口|百萬美元
IMP5330|美國自印度進口|百萬美元
[各國經濟]
ECBDFR|歐洲央行存款利率|%
ECBMRRFR|歐洲央行主要再融資利率|%
ECBASSETSW|歐洲央行總資產|百萬歐元
JPNASSETS|日本央行總資產|億日圓
IRSTCI01JPM156N|日本隔夜拆款利率|%
IRSTCI01GBM156N|英國隔夜拆款利率|%
CP0000EZ19M086NEST|歐元區 HICP|指數
CLVMNACSCAB1GQEA19|歐元區實質 GDP|百萬歐元
JPNRGDPEXP|日本實質 GDP|十億日圓
NGDPRSAXDCGBQ|英國實質 GDP|百萬英鎊
"""

# 各國模板：FRED 國碼（ISO2；OECD 序列）→ 中文
_COUNTRIES = {"JP": "日本", "KR": "韓國", "DE": "德國", "FR": "法國", "IT": "義大利", "ES": "西班牙", "GB": "英國",
              "CA": "加拿大", "AU": "澳洲", "CH": "瑞士", "SE": "瑞典", "MX": "墨西哥", "EZ": "歐元區"}
_COUNTRY_T = [("IRLTLT01{}M156N", "{} 10 年期公債殖利率", "各國利率", "%"),
              ("IR3TIB01{}M156N", "{} 3 個月拆款利率", "各國利率", "%"),
              ("LRHUTTTT{}M156S", "{}失業率", "各國經濟", "%")]

_STATES = dict(x.split(":") for x in (
    "AL:阿拉巴馬 AK:阿拉斯加 AZ:亞利桑那 AR:阿肯色 CA:加州 CO:科羅拉多 CT:康乃狄克 DE:德拉瓦 DC:華盛頓特區 FL:佛羅里達 GA:喬治亞 "
    "HI:夏威夷 ID:愛達荷 IL:伊利諾 IN:印第安納 IA:愛荷華 KS:堪薩斯 KY:肯塔基 LA:路易斯安那 ME:緬因 MD:馬里蘭 MA:麻薩諸塞 MI:密西根 "
    "MN:明尼蘇達 MS:密西西比 MO:密蘇里 MT:蒙大拿 NE:內布拉斯加 NV:內華達 NH:新罕布夏 NJ:紐澤西 NM:新墨西哥 NY:紐約州 NC:北卡羅來納 "
    "ND:北達科他 OH:俄亥俄 OK:奧克拉荷馬 OR:奧勒岡 PA:賓州 RI:羅德島 SC:南卡羅來納 SD:南達科他 TN:田納西 TX:德州 UT:猶他 VT:佛蒙特 "
    "VA:維吉尼亞 WA:華盛頓州 WV:西維吉尼亞 WI:威斯康辛 WY:懷俄明").split())
_STATE_T = [("{}UR", "{}失業率", "各州失業率", "%"), ("{}NA", "{}非農就業", "各州就業", "千人")]


# FRED 沒有，或已停更 / 落後太久的組合
_MISSING = {"LRHUTTTTCHM156S", "LRHUTTTTEZM156S", "IRLTLT01EZM156N", "IR3TIB01EZM156N", "IR3TIB01GBM156N"}


def _parse() -> list[tuple[str, str, str, str]]:
    out, cat = [], ""
    for line in _LISTS.strip().splitlines():
        if line.startswith("["):
            cat = line.strip("[]")
        elif line.strip():
            sid, name, unit = line.split("|")
            out.append((sid, name, cat, unit))
    for tpl, names in ((_COUNTRY_T, _COUNTRIES), (_STATE_T, _STATES)):
        for idf, nmf, c, unit in tpl:
            out += [(idf.format(k), nmf.format(v).strip(), c, unit) for k, v in names.items() if idf.format(k) not in _MISSING]
    return out


# (代號, 中文名稱, 分類, 單位)
EXT = _parse()

MAX_AGE_H = 20     # 超過就重抓；網站每半小時建置一次，其餘時間沿用上一版已發布的檔案
BATCH = 12         # FRED 單一請求可帶的序列數上限
START, DAILY_START = "1990-01-01", "2014-01-01"


def parse_batch(raw: bytes) -> dict[str, list[tuple[str, float]]]:
    """多序列回應：同頻率為 CSV；混合頻率為 zip（每種頻率一個 CSV）。無效代號 FRED 會自動略過。"""
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            texts = [z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".csv")]
    else:
        texts = [raw.decode("utf-8", "replace")]
    out: dict[str, list[tuple[str, float]]] = {}
    for t in texts:
        rows = list(csv.reader(io.StringIO(t)))
        if not rows or not rows[0] or rows[0][0] != "observation_date":
            continue
        for j, sid in enumerate(rows[0][1:], 1):
            data = []
            for r in rows[1:]:
                try:
                    data.append((r[0], float(r[j])))
                except (ValueError, IndexError):
                    continue
            if data:
                out[sid] = data
    return out


def fetch_batch(ids: list[str]) -> dict[str, list[tuple[str, float]]]:
    url = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + ",".join(ids) + "&cosd=" + ",".join([START] * len(ids)))
    return parse_batch(fetchers.http_get(url, timeout=40, retries=1, headers={"User-Agent": "curl/8.5.0", "Accept": "*/*"}))


def _load_prev(read) -> tuple[dict, dict]:
    """上一版的 (索引, {代號: 資料})；read(檔名) 回傳 bytes，任何失敗都當作沒有快取。"""
    try:
        idx = json.loads(read("index.json"))
        data = {}
        with ThreadPoolExecutor(max_workers=6) as ex:
            for part in ex.map(lambda f: json.loads(read(f)), idx["files"]):
                data.update(part)
        return idx, data
    except Exception:  # noqa: BLE001
        return {}, {}


def build(errors: list[str], read_prev=None, fetch=fetch_batch, now: datetime | None = None) -> dict:
    """回傳 {"index": 檔案清單與抓取時間, "files": {檔名: {代號: 資料}}, "series": 前端目錄（不含資料）}。"""
    from .fred_catalog import _freq
    now = now or datetime.now(timezone.utc)
    prev_idx, prev = _load_prev(read_prev) if read_prev else ({}, {})
    ids = [e[0] for e in EXT]
    try:
        fresh = now - datetime.fromisoformat(prev_idx["fetched_at"]) < timedelta(hours=MAX_AGE_H)
    except (KeyError, ValueError, TypeError):
        fresh = False
    # 快取仍新：只補抓清單裡新增的代號；過期：全部重抓，失敗的沿用舊值
    need = [i for i in ids if i not in prev] if fresh else ids

    def one(chunk):
        try:
            return fetch(chunk), None
        except Exception as e:  # noqa: BLE001
            return {}, f"FRED 擴充序列 {chunk[0]} 等 {len(chunk)} 條：{str(e)[-80:]}"

    got: dict = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for part, err in ex.map(one, [need[i:i + BATCH] for i in range(0, len(need), BATCH)]):
            got.update(part)
            if err:
                errors.append(err)

    # 過期重抓時若多數失敗，保留舊的抓取時間，下一輪會再試
    ok = len(got) >= len(need) * 0.5
    fetched_at = prev_idx["fetched_at"] if (fresh or (not ok and prev_idx.get("fetched_at"))) else now.isoformat(timespec="seconds")
    cats = list(dict.fromkeys(e[2] for e in EXT))
    files: dict[str, dict] = {}
    series = {}
    for sid, name, cat, unit in EXT:
        if sid in got:
            data = got[sid]
            freq = _freq(data)
            if freq in ("日", "週"):
                data = [x for x in data if x[0] >= DAILY_START]
            data = [[d, float(f"{v:.6g}")] for d, v in data]
        else:
            data = prev.get(sid)
        if not data:
            continue
        fn = f"{cats.index(cat)}.json"
        files.setdefault(fn, {})[sid] = data
        series[sid] = {"name": name, "cat": cat, "unit": unit, "freq": _freq(data), "last": data[-1][0], "x": "fred_x/" + fn}
    return {"index": {"fetched_at": fetched_at, "files": sorted(files)}, "files": files, "series": series,
            "fetched": len(got), "reused": len(series) - len([s for s in series if s in got])}
