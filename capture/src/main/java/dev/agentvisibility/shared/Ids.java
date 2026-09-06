package dev.agentvisibility.shared;

import java.security.SecureRandom;
import java.util.UUID;

public final class Ids {
  private static final SecureRandom RANDOM = new SecureRandom();

  private Ids() {}

  public static UUID next() {
    long high = (System.currentTimeMillis() << 16) | 0x7000 | RANDOM.nextInt(4096);
    long low = (RANDOM.nextLong() & 0x3fffffffffffffffL) | 0x8000000000000000L;
    return new UUID(high, low);
  }
}
