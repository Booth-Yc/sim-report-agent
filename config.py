"""
配置层 —— 集中管理所有可调参数，配置与逻辑分离。

工程实践要点：
- 所有阈值、路径、开关集中在一处，不散落在代码各处（消除魔法数字）
- 支持环境变量覆盖，无需改代码即可适配不同场景
- 启动时做配置校验，错误配置尽早暴露，而不是跑到一半才崩
- 纯标准库实现，克隆即用
"""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AnalysisConfig:
    """分析配置。frozen 保证运行时不被意外修改。"""

    safety_limit: float = 1.0          # 安全系数下限，低于此值判为不达标
    outlier_sigma: float = 1.8         # 异常检测的偏离阈值（标准差倍数）
    top_n: int = 3                     # 风险排序取前 N 个
    stress_key: str = "max_stress"
    displacement_key: str = "max_displacement"
    safety_key: str = "safety_factor"
    case_key: str = "case"
    required_columns: tuple = field(default=(
        "case", "max_stress", "max_displacement", "safety_factor"
    ))

    def __post_init__(self):
        """配置校验：把非法配置挡在启动阶段。"""
        if self.safety_limit <= 0:
            raise ValueError(f"safety_limit 必须为正数，当前为 {self.safety_limit}")
        if self.outlier_sigma <= 0:
            raise ValueError(f"outlier_sigma 必须为正数，当前为 {self.outlier_sigma}")
        if not 1 <= self.top_n <= 50:
            raise ValueError(f"top_n 需在 1~50 之间，当前为 {self.top_n}")
        missing = {"case", "max_stress", "max_displacement", "safety_factor"} - set(self.required_columns)
        if missing:
            raise ValueError(f"required_columns 缺少必要字段：{sorted(missing)}")

    @classmethod
    def from_env(cls, prefix: str = "SIMREPORT_") -> "AnalysisConfig":
        """从环境变量覆盖配置，便于在 CI / 不同客户现场定制而无需改代码。"""
        def env_float(name, default):
            raw = os.getenv(prefix + name)
            return float(raw) if raw is not None else default

        def env_int(name, default):
            raw = os.getenv(prefix + name)
            return int(raw) if raw is not None else default

        return cls(
            safety_limit=env_float("SAFETY_LIMIT", 1.0),
            outlier_sigma=env_float("OUTLIER_SIGMA", 1.8),
            top_n=env_int("TOP_N", 3),
        )
