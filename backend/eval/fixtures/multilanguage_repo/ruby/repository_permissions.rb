module RepositoryPermissions
  ROLE_RANK = {
    "viewer" => 0,
    "developer" => 1,
    "maintainer" => 2,
    "owner" => 3
  }.freeze

  def self.can_publish?(role)
    ROLE_RANK.fetch(role, -1) >= ROLE_RANK.fetch("maintainer")
  end
end
