from .cordon import CordonBadNode
from .redis_failover import FailoverRedis
from .restart import RestartCrashlooping
from .rollback import RollbackLastDeploy
from .scale_out import ScaleOut

ACTIONS = {
    a.name: a for a in (RestartCrashlooping, ScaleOut, FailoverRedis, RollbackLastDeploy, CordonBadNode)
}
