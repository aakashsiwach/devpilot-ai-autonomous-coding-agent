module ArtifactRetention
  def self.deletion_date(created_at, retention_days)
    raise ArgumentError, "retention must be positive" unless retention_days.to_i.positive?

    created_at + retention_days.to_i * 86_400
  end
end
