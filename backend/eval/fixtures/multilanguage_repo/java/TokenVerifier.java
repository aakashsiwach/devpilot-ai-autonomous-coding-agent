package devpilot.eval;

import java.time.Instant;
import java.util.Map;

/** Minimal fixture used by the labeled repository-retrieval smoke benchmark. */
public final class TokenVerifier {
    public Map<String, Object> verifyClaims(Map<String, Object> claims) {
        Object expiration = claims.get("exp");
        if (!(expiration instanceof Number) || ((Number) expiration).longValue() <= Instant.now().getEpochSecond()) {
            throw new SecurityException("expired token");
        }
        if (claims.get("iss") == null || claims.get("aud") == null) {
            throw new SecurityException("missing issuer or audience");
        }
        return claims;
    }
}
