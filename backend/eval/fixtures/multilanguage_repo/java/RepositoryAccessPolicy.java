package devpilot.eval;

import java.util.Map;
import java.util.Set;

public final class RepositoryAccessPolicy {
    private static final Map<String, Integer> ROLE_RANK = Map.of(
        "viewer", 0, "developer", 1, "maintainer", 2, "owner", 3
    );

    public boolean canPublish(String role) {
        return ROLE_RANK.getOrDefault(role, -1) >= ROLE_RANK.get("maintainer");
    }
}
