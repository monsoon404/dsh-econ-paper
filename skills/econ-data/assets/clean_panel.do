*===============================================================================
* clean_panel.do —— 面板清洗模板（纯 Stata 版）
*
* 与 clean_panel.py 的规则一致：import → merge → 边界 → 缩尾 → 面板核验。
* 只改【参数区】，执行区一般不动。运行：
*   python ../econ-stata/scripts/stata_run.py "C:/proj/03_code/01_clean.do"
*
* 三条红线：
*   1. 缺失值不随意填 0（"未披露" ≠ 零）
*   2. 缩尾必须在所有 merge 之后
*   3. 异常值先判经济边界，再统计缩尾
*===============================================================================
clear all
set more off
set linesize 200
capture log close

*-------------------------------------------------------------------------------
* 【参数区】
*-------------------------------------------------------------------------------
local panel    "C:/proj/02_data/raw/panel.xlsx"
local sheet    "回归面板"
local cleanout "C:/proj/02_data/clean/panel_clean.dta"
local outdir   "C:/proj/04_output"

local idvar    stkcd
local timevar  year
local indvar   ind2n          // 已 encode 的数值行业变量；无则留空

* 需要缩尾的连续变量（虚拟/计数/已取对数的不放）
local winvars  tfp service_ratio Size Lev ROA ROE ATO CashFlow Growth TobinQ
local wlo      1
local whi      99

* 经济边界：变量:下限:上限（空表示不限），超出置缺失
*   例：rd:.:100   Lev:0:1
local bounds   "rd:.:100 Lev:0:1 TobinQ:0:."

* 附表：路径|sheet|保留变量|是否先聚合（1=按 id-time 求和）
local auxtables ""

* 可选：需要保留的变量（空=全部）
local keepvars ""

*-------------------------------------------------------------------------------
* 【执行区】
*-------------------------------------------------------------------------------
capture mkdir "`outdir'"

di as result "===== 1. 导入主面板 ====="
import excel using "`panel'", sheet("`sheet'") firstrow clear
di as result "初始观测: " _N
local N0 = _N

capture confirm string variable `idvar'
if _rc == 0 {
    * 字符串 ID 保留前导零；merge 时两边都应是字符串
    di as txt "  `idvar' 为字符串，保留"
}

di as result "===== 2. 唯一性检查 ====="
duplicates report `idvar' `timevar'
capture isid `idvar' `timevar'
if _rc {
    di as error "  (`idvar', `timevar') 不唯一；merge 前必须去重"
}

di as result "===== 3. 合并附表（必须在缩尾之前）====="
if `"`auxtables'"' != "" {
    foreach t of local auxtables {
        local fpath = word(`"`t'"', 1, "|")
        local fsheet = word(`"`t'"', 2, "|")
        local fvars  = word(`"`t'"', 3, "|")
        local fagg   = word(`"`t'"', 4, "|")
        di as result "  合并: `fpath'（聚合=`fagg'）"
        preserve
        import excel using "`fpath'", sheet("`fsheet'") firstrow clear
        if "`fagg'" == "1" {
            collapse (sum) `fvars', by(`idvar' `timevar')
        }
        else {
            keep `idvar' `timevar' `fvars'
            duplicates drop `idvar' `timevar', force
        }
        tempfile aux
        save `aux'
        restore
        merge m:1 `idvar' `timevar' using `aux', keep(match master) nogen
    }
}

di as result "===== 4. 经济边界（置缺失，不缩尾）====="
foreach item of local bounds {
    local v   = substr("`item'", 1, strpos("`item'", ":") - 1)
    local rest = substr("`item'", strpos("`item'", ":") + 1, .)
    local lo  = substr("`rest'", 1, strpos("`rest'", ":") - 1)
    local hi  = substr("`rest'", strpos("`rest'", ":") + 1, .)
    capture confirm numeric variable `v'
    if _rc == 0 {
        local nbad = 0
        if "`lo'" != "." {
            quietly count if !missing(`v') & `v' < `lo'
            local nbad = `nbad' + r(N)
            replace `v' = . if !missing(`v') & `v' < `lo'
        }
        if "`hi'" != "." {
            quietly count if !missing(`v') & `v' > `hi'
            local nbad = `nbad' + r(N)
            replace `v' = . if !missing(`v') & `v' > `hi'
        }
        di as result "  `v': 超界 `nbad' 个观测置缺失（边界 `lo'–`hi'）"
    }
}

di as result "===== 5. 缩尾（所有 merge 之后）====="
foreach v of local winvars {
    capture confirm numeric variable `v'
    if _rc == 0 {
        quietly summarize `v', detail
        if r(N) > 0 {
            local lo = r(p`wlo')
            local hi = r(p`whi')
            quietly count if !missing(`v') & (`v' < `lo' | `v' > `hi')
            local ncut = r(N)
            replace `v' = `lo' if !missing(`v') & `v' < `lo'
            replace `v' = `hi' if !missing(`v') & `v' > `hi'
            di as result "  `v': N=" %8.0f r(N) "，缩尾 `ncut' 个"
        }
    }
}

di as result "===== 6. 面板设置 ====="
xtset `idvar' `timevar'
xtdescribe

di as result "===== 7. 派生变量（按需取消注释）====="
* gen ln_size = ln(Size)
* gen ln_patent = ln(patent + 1)
* bysort `idvar' (`timevar'): gen L_x = x[_n-1] if `idvar' == `idvar'[_n-1]

di as result "===== 8. 清洗后核验 ====="
foreach v of local winvars {
    capture confirm numeric variable `v'
    if _rc == 0 {
        quietly summarize `v'
        if r(N) > 0 {
            di as result "  `v': N=" %8.0f r(N) " mean=" %9.4f r(mean) ///
                " min=" %9.4f r(min) " max=" %9.4f r(max)
        }
    }
}
quietly count if missing(`idvar') | missing(`timevar')
if r(N) > 0 di as error "  警告: 有 " r(N) " 条缺失 ID/时间"

di as result "===== 9. 保存 ====="
if `"`keepvars'"' != "" {
    keep `idvar' `timevar' `keepvars'
}
compress
save "`cleanout'", replace
di as result "  已保存: `cleanout'（初始 `N0' → 当前 " _N "）"
di as result "注意: 缩尾不改变 N；若 N 变小，是缺失/FE/singleton 造成，论文要交代"

capture log close
di "CLEAN_DONE"
